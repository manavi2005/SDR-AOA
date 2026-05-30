#!/usr/bin/env python3
"""
fetch_fcc_fm.py - Authoritative FM station metadata from the FCC FM Query.

This replaces the brittle HTML scraping in build_chicago_stations.py
(RadioLineup / WorldRadioMap) with the FCC's licensed-station database. The FCC
FM Query exposes a pipe-delimited text output (list=4) containing callsign,
frequency, service class, license status, transmitter GPS (lat/lon), ERP, and
HAAT for every full-power FM station in a state.

Pipeline:
  1. Download the FM Query text output per state (default: IL).
  2. Parse the "|"-delimited rows and convert DMS lat/lon to decimal degrees.
  3. Filter to stations within --radius-miles of a reference point
     (default: downtown Chicago) using a haversine distance.
  4. Keep the closest licensed station per 0.1 MHz channel (co-channel stations
     at the edge of the metro are dominated by the nearest transmitter, and the
     C++ pipeline keys metadata by frequency rounded to 0.1 MHz).
  5. Write the project metadata CSV. The first 9 columns match the schema that
     analyze_multistation_aoa.cpp already reads; the GPS/ERP/HAAT columns are
     appended after them, so the existing C++ loader keeps working unchanged.

No third-party dependencies (stdlib urllib only).

CDBS is frozen for radio/TV; the FM Query and LMS public files are the current
authoritative sources. See:
  https://www.fcc.gov/media/radio/fm-query
  https://www.fcc.gov/media/radio/am-fm-tv-textlist-key
"""

import argparse
import csv
import math
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

FCC_FMQ_URL = "https://transition.fcc.gov/fcc-bin/fmq"

# Reference point for the distance/bearing filter (downtown Chicago).
DEFAULT_REF_LAT = 41.8781
DEFAULT_REF_LON = -87.6298

EARTH_RADIUS_MI = 3958.7613

# Field indices into line.split("|"). Index 0 is the empty leading field, so
# these are the human-visible column number minus one. Verified against live
# FM Query output (list=4) on 2026-05-29.
F_CALL = 1
F_FREQ = 2
F_SERVICE = 3
F_CHANNEL = 4
F_DIRECTIONAL = 5
F_CLASS = 7         # domestic (U.S.) station class: A, B1, B, C3, C2, C1, C, C0
F_STATUS = 9        # LIC / CP / APP / STA ...
F_CITY = 10
F_STATE = 11
F_ERP_KW = 14       # horizontal ERP in kW
F_HAAT_M = 16       # horizontal HAAT in meters
F_FACID = 18
F_LAT_NS = 19
F_LAT_D = 20
F_LAT_M = 21
F_LAT_S = 22
F_LON_EW = 23
F_LON_D = 24
F_LON_M = 25
F_LON_S = 26
F_LICENSEE = 27
MIN_FIELDS = 28     # need index F_LICENSEE (27) to exist

# Prefer licensed stations, then construction permits, over raw applications.
STATUS_PRIORITY = {"LIC": 3, "STA": 2, "CP": 2, "APP": 1}

OUTPUT_FIELDS = [
    # --- columns 0-8: read by analyze_multistation_aoa.cpp load_station_metadata ---
    "freq_mhz",
    "callsign",
    "station_name",
    "city",
    "hd_radio",
    "has_repeaters_or_boosters",
    "exclude_reason",
    "use_for_aoa",
    "source_url",
    # --- appended FCC columns (ignored by the current C++ loader) ---
    "lat",
    "lon",
    "erp_kw",
    "haat_m",
    "fcc_class",
    "fcc_status",
    "distance_mi",
    "bearing_from_ref_deg",
    "facility_id",
    "licensee",
]


def parse_float(text):
    """Pull the first numeric value out of a field like '6.     kW' or '100.0'."""
    match = re.search(r"[-+]?\d*\.?\d+", text)
    return float(match.group()) if match else None


def dms_to_decimal(deg, minute, sec, hemisphere):
    """Convert degrees/minutes/seconds + N/S/E/W hemisphere to decimal degrees."""
    value = abs(deg) + minute / 60.0 + sec / 3600.0
    if hemisphere.strip().upper() in ("S", "W"):
        value = -value
    return value


def haversine_miles(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return EARTH_RADIUS_MI * 2 * math.asin(math.sqrt(a))


def initial_bearing_deg(lat1, lon1, lat2, lon2):
    """Great-circle initial bearing from point 1 to point 2, in [0, 360)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlmb = math.radians(lon2 - lon1)
    y = math.sin(dlmb) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dlmb)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def status_rank(status):
    return STATUS_PRIORITY.get(status.strip().upper(), 0)


def build_query_url(state, service):
    params = {
        "state": state,
        "serv": service,
        "freq": "0.0",
        "fre2": "107.9",
        "list": "4",  # pipe-delimited text output
    }
    return f"{FCC_FMQ_URL}?{urllib.parse.urlencode(params)}"


def http_get(url, timeout=90):
    """Fetch a URL as text.

    transition.fcc.gov accepts the TCP/TLS connection but never sends an HTTP
    response line to Python's urllib, so urllib hangs until it times out. curl
    handles the same request fine, so prefer curl when available and fall back to
    urllib only if curl is missing (e.g. a stripped-down environment).
    """
    curl = shutil.which("curl")
    if curl:
        try:
            result = subprocess.run(
                [curl, "-fsSL", "--max-time", str(timeout), url],
                capture_output=True, text=True, timeout=timeout + 15,
            )
            if result.returncode == 0 and result.stdout:
                return result.stdout
            sys.stderr.write(
                f"curl failed (exit {result.returncode}): "
                f"{result.stderr.strip()[:200]}; falling back to urllib...\n"
            )
        except (subprocess.SubprocessError, OSError) as exc:
            sys.stderr.write(f"curl error ({exc}); falling back to urllib...\n")

    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (ie497-fetch-fcc-fm)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_state(state, service):
    """Return the raw "|"-delimited rows (lines starting with '|') for a state."""
    url = build_query_url(state, service)
    text = http_get(url)
    rows = [line for line in text.splitlines() if line.startswith("|")]
    print(f"FCC FM Query [{state}/{service}]: {len(rows)} raw records")
    return url, rows


def rows_from_file(path):
    """Read raw FM Query text (list=4 output) saved to a local file."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    rows = [line for line in text.splitlines() if line.startswith("|")]
    print(f"Local file {path}: {len(rows)} raw records")
    return f"{FCC_FMQ_URL} (list=4 text export)", rows


def parse_row(line, source_url, ref_lat, ref_lon):
    parts = line.split("|")
    if len(parts) < MIN_FIELDS:
        return None

    def f(i):
        return parts[i].strip()

    freq = parse_float(f(F_FREQ))
    if freq is None or not (87.5 <= freq <= 108.0):
        return None

    try:
        lat = dms_to_decimal(
            parse_float(f(F_LAT_D)), parse_float(f(F_LAT_M)),
            parse_float(f(F_LAT_S)), f(F_LAT_NS),
        )
        lon = dms_to_decimal(
            parse_float(f(F_LON_D)), parse_float(f(F_LON_M)),
            parse_float(f(F_LON_S)), f(F_LON_EW),
        )
    except (TypeError, ValueError):
        return None

    callsign = f(F_CALL)
    if not callsign:
        return None

    distance_mi = haversine_miles(ref_lat, ref_lon, lat, lon)
    bearing = initial_bearing_deg(ref_lat, ref_lon, lat, lon)

    return {
        "freq_mhz": round(freq, 1),
        "callsign": callsign,
        "station_name": callsign,
        "city": f(F_CITY).title(),
        "hd_radio": "UNKNOWN",  # not in FCC FM Query; fill via IBOC detection / HD guide
        "has_repeaters_or_boosters": "UNKNOWN",  # derivable from serv=FB query (future)
        "exclude_reason": (
            "auto-imported from FCC FM Query; HD status UNKNOWN "
            "(verify via IBOC sideband detection or HD Radio guide)"
        ),
        "use_for_aoa": "YES",
        "source_url": source_url,
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "erp_kw": parse_float(f(F_ERP_KW)),
        "haat_m": parse_float(f(F_HAAT_M)),
        "fcc_class": f(F_CLASS),
        "fcc_status": f(F_STATUS),
        "distance_mi": round(distance_mi, 2),
        "bearing_from_ref_deg": round(bearing, 2),
        "facility_id": f(F_FACID),
        "licensee": f(F_LICENSEE),
        # internal sort keys, stripped before writing
        "_distance": distance_mi,
        "_status_rank": status_rank(f(F_STATUS)),
    }


def better(candidate, existing):
    """Prefer higher license status, then the closer transmitter."""
    if candidate["_status_rank"] != existing["_status_rank"]:
        return candidate["_status_rank"] > existing["_status_rank"]
    return candidate["_distance"] < existing["_distance"]


def collect_stations(states, service, radius_miles, ref_lat, ref_lon, raw_file=None):
    best_by_freq = {}
    seen = 0
    kept_in_radius = 0

    sources = [("file", raw_file)] if raw_file else [("state", s) for s in states]
    for kind, value in sources:
        if kind == "file":
            source_url, rows = rows_from_file(value)
        else:
            source_url, rows = fetch_state(value, service)
        for line in rows:
            station = parse_row(line, source_url, ref_lat, ref_lon)
            if station is None:
                continue
            seen += 1
            if station["_distance"] > radius_miles:
                continue
            kept_in_radius += 1
            key = station["freq_mhz"]
            if key not in best_by_freq or better(station, best_by_freq[key]):
                best_by_freq[key] = station

    print(
        f"Parsed {seen} stations; {kept_in_radius} within {radius_miles:.0f} mi; "
        f"{len(best_by_freq)} unique FM channels after closest-per-frequency dedup."
    )
    return [best_by_freq[k] for k in sorted(best_by_freq)]


def write_csv(stations, output_path):
    if output_path.exists():
        backup = output_path.with_suffix(output_path.suffix + ".bak")
        backup.write_bytes(output_path.read_bytes())
        print(f"Backed up existing metadata to {backup}")

    with open(output_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        for station in stations:
            writer.writerow({key: station.get(key, "") for key in OUTPUT_FIELDS})

    print(f"Wrote {len(stations)} stations to {output_path}")


def main():
    repo_root = Path(__file__).resolve().parents[1]
    default_output = repo_root / "data" / "chicago_fm_station_metadata.csv"

    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--states", default="IL",
                        help="comma-separated state codes to query (default: IL). "
                             "Add IN,WI to include nearby out-of-state transmitters.")
    parser.add_argument("--service", default="FM",
                        help="FCC service code (default: FM = full power). "
                             "FL = LPFM, FX = translator, FB = booster.")
    parser.add_argument("--radius-miles", type=float, default=75.0,
                        help="keep stations within this distance of the reference point")
    parser.add_argument("--ref-lat", type=float, default=DEFAULT_REF_LAT,
                        help="reference latitude for distance/bearing (default: Chicago). "
                             "Set this to the receiver location once known.")
    parser.add_argument("--ref-lon", type=float, default=DEFAULT_REF_LON,
                        help="reference longitude for distance/bearing (default: Chicago)")
    parser.add_argument("--output", type=Path, default=default_output,
                        help=f"output CSV path (default: {default_output})")
    parser.add_argument("--raw-file", type=Path, default=None,
                        help="parse raw FM Query text (list=4) from a local file "
                             "instead of fetching over the network")
    args = parser.parse_args()

    states = [s.strip().upper() for s in args.states.split(",") if s.strip()]

    try:
        stations = collect_stations(
            states, args.service, args.radius_miles, args.ref_lat, args.ref_lon,
            raw_file=args.raw_file,
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"Error: failed to reach the FCC FM Query: {exc}", file=sys.stderr)
        print("Tip: download the query text manually and pass it with --raw-file. e.g.\n"
              "  curl -fsSL 'https://transition.fcc.gov/fcc-bin/fmq?state=IL&serv=FM&"
              "freq=0.0&fre2=107.9&list=4' -o il_fm.txt\n"
              "  python fetch_fcc_fm.py --raw-file il_fm.txt --radius-miles 75",
              file=sys.stderr)
        return 1

    if not stations:
        print("No stations matched the filters; nothing written.", file=sys.stderr)
        return 1

    write_csv(stations, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
