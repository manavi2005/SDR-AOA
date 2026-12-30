#!/usr/bin/env python3
"""Decode a raw ADS-B IQ capture into an SDR-Studio recording JSON.

One command turns any capture into a recording the Explorer can replay — no app
reconfiguration needed; drop the output in ``static/data/`` and it auto-appears.

Pipeline: dump1090 (demod, Beast/mlat output) -> pyModeS (DF17 CPR positions,
callsigns) -> per-aircraft tracks with az/el/range from the receiver.

Example:
  python3 scripts/decode_capture.py \
      --iq /path/rx1.dat --iformat SC16Q11 --fs 2.4 \
      --lat 41.88279 --lon -87.64671 --name dec14 --title "Dec-14 · Chicago"

Requires: dump1090 (dump1090-fa) on PATH or via --dump1090, and pyModeS.
"""
import argparse, json, math, os, shutil, subprocess, sys, tempfile

R_EARTH = 6371000.0


def find_dump1090(explicit):
    if explicit:
        return explicit
    for c in ("dump1090", "dump1090-fa", "dump1090-mutability"):
        p = shutil.which(c)
        if p:
            return p
    for p in ("/opt/homebrew/opt/dump1090-fa/bin/dump1090", "/usr/bin/dump1090", "/usr/local/bin/dump1090"):
        if os.path.exists(p):
            return p
    sys.exit("error: dump1090 not found; install dump1090-fa or pass --dump1090 /path/to/dump1090")


def run_dump1090(dump, iq, iformat, out_path):
    cmd = [dump, "--ifile", iq, "--iformat", iformat, "--mlat"]
    with open(out_path, "w") as f:
        p = subprocess.run(cmd, stdout=f, stderr=subprocess.DEVNULL)
    if not os.path.getsize(out_path):
        sys.exit("error: dump1090 produced no output (check --iformat / file)")


# ADS-B emitter category (identification messages, TC 1-4) -> coarse type bucket
_CAT_A = {0: "Unknown", 1: "Light", 2: "Small jet", 3: "Large jet", 4: "Large jet", 5: "Heavy jet", 6: "High-perf", 7: "Rotary"}
_CAT_B = {1: "Glider", 2: "Lighter-air", 3: "Parachute", 4: "Ultralight", 6: "UAV", 7: "Space"}


def type_of(tc, cat):
    if tc == 4:
        return _CAT_A.get(cat, "Unknown")
    if tc == 3:
        return _CAT_B.get(cat, "Other")
    if tc == 2:
        return "Surface"
    return "Unknown"


def enu(lat, lon, alt_m, rx_lat, rx_lon, rx_alt):
    dlat = math.radians(lat - rx_lat); dlon = math.radians(lon - rx_lon)
    E = dlon * math.cos(math.radians(rx_lat)) * R_EARTH
    N = dlat * R_EARTH; U = alt_m - rx_alt
    rng = math.sqrt(E * E + N * N + U * U)
    az = math.degrees(math.atan2(E, N)) % 360
    el = math.degrees(math.asin(max(-1, min(1, U / max(rng, 1)))))
    return az, el, rng


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iq", required=True, help="raw IQ capture (e.g. rx1.dat)")
    ap.add_argument("--iformat", default="SC16Q11", help="UC8 | SC16 | SC16Q11 (default SC16Q11)")
    ap.add_argument("--fs", type=float, default=2.4, help="sample rate MHz (metadata only)")
    ap.add_argument("--lat", type=float, required=True, help="receiver latitude")
    ap.add_argument("--lon", type=float, required=True, help="receiver longitude")
    ap.add_argument("--alt", type=float, default=180.0, help="receiver altitude m MSL (default 180)")
    ap.add_argument("--name", required=True, help="short id -> static/data/<name>.json")
    ap.add_argument("--title", default=None, help="human title shown in the app")
    ap.add_argument("--out-dir", default=None, help="output dir (default <studio>/static/data)")
    ap.add_argument("--dump1090", default=None, help="path to dump1090 binary")
    ap.add_argument("--min-points", type=int, default=2, help="min track points to keep an aircraft")
    args = ap.parse_args()

    try:
        import pyModeS as pms
    except ImportError:
        sys.exit("error: pyModeS not installed (pip install pyModeS)")

    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = args.out_dir or os.path.normpath(os.path.join(here, "..", "static", "data"))
    os.makedirs(out_dir, exist_ok=True)
    dump = find_dump1090(args.dump1090)

    print(f"[1/3] demodulating {args.iq} with {os.path.basename(dump)} …", flush=True)
    beast = os.path.join(tempfile.gettempdir(), f"sdrstudio_{args.name}_beast.txt")
    run_dump1090(dump, args.iq, args.iformat, beast)

    print("[2/3] decoding DF17 positions …", flush=True)
    ac = {}; heard = set(); tmax = 0.0
    for line in open(beast):
        line = line.strip()
        if not (line.startswith("@") and line.endswith(";")) or len(line) < 14:
            continue
        ts = int(line[1:13], 16) / 12e6; msg = line[13:-1]
        try:
            if pms.df(msg) not in (17, 18) or pms.crc(msg) != 0:
                continue
            icao = pms.adsb.icao(msg); tc = pms.adsb.typecode(msg)
        except Exception:
            continue
        if not icao or tc is None:
            continue
        tmax = max(tmax, ts); heard.add(icao.lower())
        d = ac.setdefault(icao, {"callsign": None, "pos": [], "surf": [], "type": None})
        if 5 <= tc <= 8:   # surface position (taxiing / stationary ground transmitters)
            try:
                pos = pms.adsb.surface_position_with_ref(msg, args.lat, args.lon)
                sv = pms.adsb.surface_velocity(msg)   # (speed_kt, heading_deg, vr, type)
            except Exception:
                continue
            if pos:
                spd = sv[0] if sv and sv[0] is not None else 0.0
                hdg = sv[1] if sv and sv[1] is not None else 0.0
                d["surf"].append((ts, pos[0], pos[1], float(spd), float(hdg)))
            continue
        if 1 <= tc <= 4:
            try:
                cs = pms.adsb.callsign(msg).strip().replace("_", "")
                if cs:
                    d["callsign"] = cs
            except Exception:
                pass
            try:
                t = type_of(tc, pms.adsb.category(msg))
                if t and t != "Unknown":
                    d["type"] = t
            except Exception:
                pass
        elif 9 <= tc <= 18:
            try:
                pos = pms.adsb.position_with_ref(msg, args.lat, args.lon)
                alt = pms.adsb.altitude(msg)
            except Exception:
                continue
            if pos and alt is not None:
                d["pos"].append((ts, pos[0], pos[1], alt * 0.3048))

    print("[3/3] building tracks …", flush=True)
    # nearby airports (lat, lon) for labelling surface transmitters
    AIRPORTS = {"ORD": (41.9786, -87.9048), "MDW": (41.7860, -87.7524)}

    def nearest_airport(lat, lon):
        best, bd = "", 1e9
        for name, (la, lo) in AIRPORTS.items():
            d = (la - lat) ** 2 + (lo - lon) ** 2
            if d < bd: bd, best = d, name
        return best if bd < 0.09 else ""   # ~30 km

    out = []; surf_out = []
    for icao, d in ac.items():
        P = sorted(d["pos"]); pts = []; last = -9
        for (t, lat, lon, alt_m) in P:
            az, el, rng = enu(lat, lon, alt_m, args.lat, args.lon, args.alt)
            if rng > 300000 or alt_m < -100 or (pts and t - last < 1.5):
                continue
            last = t
            pts.append({"t": round(t, 1), "lat": round(lat, 5), "lon": round(lon, 5),
                        "alt": round(alt_m), "az": round(az, 1), "el": round(el, 2), "rng": round(rng / 1000, 1)})
        if len(pts) >= args.min_points:
            out.append({"icao": icao, "callsign": d["callsign"] or "", "type": d.get("type") or "Unknown", "n": len(pts), "track": pts})
        # surface track (ground transmitters)
        S = sorted(d["surf"]); spts = []; slast = -9
        for (t, lat, lon, spd, hdg) in S:
            _, _, rng = enu(lat, lon, args.alt, args.lat, args.lon, args.alt)
            if rng > 80000 or (spts and t - slast < 2.0):
                continue
            slast = t
            spts.append({"t": round(t, 1), "lat": round(lat, 5), "lon": round(lon, 5),
                         "spd": round(spd, 1), "hdg": round(hdg, 1), "rng": round(rng / 1000, 1)})
        if len(spts) >= 1:
            apt = nearest_airport(spts[-1]["lat"], spts[-1]["lon"])
            mov = max((p["spd"] for p in spts), default=0)
            surf_out.append({"icao": icao, "callsign": d["callsign"] or "", "type": d.get("type") or "Unknown",
                             "airport": apt, "moving": mov > 3, "n": len(spts), "track": spts})
    out.sort(key=lambda a: -a["n"])
    surf_out.sort(key=lambda a: -a["n"])

    data = {"name": args.name, "title": args.title or args.name,
            "receiver": {"lat": args.lat, "lon": args.lon, "alt": args.alt},
            "fs_mhz": args.fs, "duration_s": round(tmax, 1),
            "n_heard": len(heard), "n_aircraft": len(out), "aircraft": out,
            "n_surface": len(surf_out), "surface": surf_out}
    out_path = os.path.join(out_dir, f"{args.name}.json")
    json.dump(data, open(out_path, "w"), separators=(",", ":"))
    print(f"\n✓ {args.name}: {len(heard)} heard, {len(out)} airborne, {len(surf_out)} surface, ~{tmax:.0f}s")
    print(f"  wrote {out_path} ({os.path.getsize(out_path) // 1024} KB)")
    print("  it will appear in the Recording Explorer's recording picker automatically.")


if __name__ == "__main__":
    main()
