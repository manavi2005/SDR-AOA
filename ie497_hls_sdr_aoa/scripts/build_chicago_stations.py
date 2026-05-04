import csv
import re
import requests
from bs4 import BeautifulSoup

RADIO_LINEUP_URL = "https://www.radiolineup.com/locate/Chicago-IL"
WORLD_RADIO_MAP_URL = "https://worldradiomap.com/us-il/chicago"
OUTPUT_FILE = "../data/chicago_fm_station_metadata.csv"


def extract_callsign(text):
    text = text.upper()

    # Reject translators like W240DE.
    if re.search(r"\b[WK]\d{3}[A-Z]{2}\b", text):
        return "UNKNOWN"

    # Valid main callsigns usually start with W/K and are 3-4 letters,
    # optionally with -FM or -LP.
    matches = re.findall(r"\b[WK][A-Z]{2,3}(?:-FM|-LP)?\b", text)
    return matches[0] if matches else "UNKNOWN"


def parse_frequency(text):
    match = re.search(r"(\d{2,3}\.\d)", text)
    if not match:
        return None

    freq = round(float(match.group(1)), 1)
    return freq if 87.5 <= freq <= 108.0 else None


def is_junk_station_text(text):
    upper = text.upper()

    if any(hd in upper for hd in ["HD2", "HD3", "HD4"]):
        return True

    # Reject translators like W240DE.
    if re.search(r"\b[WK]\d{3}[A-Z]{2}\b", upper):
        return True

    return False


def fetch_radio_lineup():
    response = requests.get(RADIO_LINEUP_URL, timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.content, "html.parser")
    best_by_freq = {}
    total_seen = 0

    for row in soup.find_all("tr"):
        cols = row.find_all("td")
        if len(cols) < 5:
            continue

        freq = parse_frequency(cols[0].get_text(" ", strip=True))
        if freq is None:
            continue

        callsign = extract_callsign(cols[1].get_text(" ", strip=True))
        if callsign == "UNKNOWN":
            continue

        station_format = cols[2].get_text(" ", strip=True)
        distance_text = cols[3].get_text(" ", strip=True)
        city_text = cols[4].get_text(" ", strip=True)

        total_seen += 1

        distance_match = re.search(r"([\d.]+)", distance_text)
        distance = float(distance_match.group(1)) if distance_match else 9999.0

        station = {
            "freq_mhz": freq,
            "callsign": callsign,
            "station_name": callsign,
            "city": city_text if city_text else "Chicago-area",
            "hd_radio": "UNKNOWN",
            "has_repeaters_or_boosters": "UNKNOWN",
            "exclude_reason": (
                f"auto-imported from RadioLineup; "
                f"format={station_format}; distance={distance_text}; "
                f"verify HD/repeater/booster/tower info before final AoA"
            ),
            "use_for_aoa": "YES",
            "source_url": RADIO_LINEUP_URL,
            "_distance": distance,
        }

        # Keep closest listed station for each frequency.
        if freq not in best_by_freq or distance < best_by_freq[freq]["_distance"]:
            best_by_freq[freq] = station

    print(
        f"RadioLineup: saw {total_seen} valid FM rows, "
        f"kept {len(best_by_freq)} closest-per-frequency rows."
    )
    return list(best_by_freq.values())


def fetch_world_radio_map():
    response = requests.get(WORLD_RADIO_MAP_URL, timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.content, "html.parser")
    best_by_freq = {}
    total_seen = 0

    for row in soup.find_all("tr"):
        cols = row.find_all("td")
        if len(cols) < 2:
            continue

        freq = parse_frequency(cols[0].get_text(" ", strip=True))
        if freq is None:
            continue

        station_text = cols[1].get_text(" ", strip=True)

        if is_junk_station_text(station_text):
            continue

        callsign = extract_callsign(station_text)
        if callsign == "UNKNOWN":
            continue

        total_seen += 1

        station = {
            "freq_mhz": freq,
            "callsign": callsign,
            "station_name": station_text,
            "city": "Chicago-area",
            "hd_radio": "UNKNOWN",
            "has_repeaters_or_boosters": "UNKNOWN",
            "exclude_reason": (
                "auto-imported from WorldRadioMap; "
                "verify HD/repeater/booster/tower info before final AoA"
            ),
            "use_for_aoa": "YES",
            "source_url": WORLD_RADIO_MAP_URL,
        }

        if freq not in best_by_freq:
            best_by_freq[freq] = station

    print(
        f"WorldRadioMap: saw {total_seen} usable FM rows, "
        f"kept {len(best_by_freq)} unique frequencies."
    )
    return list(best_by_freq.values())


def strip_internal(row):
    row = dict(row)
    row.pop("_distance", None)
    return row


def enrich_existing(existing, incoming):
    if existing["callsign"] == "UNKNOWN" and incoming["callsign"] != "UNKNOWN":
        existing["callsign"] = incoming["callsign"]
        existing["station_name"] = incoming["station_name"]
        existing["city"] = incoming["city"]
        existing["use_for_aoa"] = incoming["use_for_aoa"]

    if incoming["exclude_reason"] not in existing["exclude_reason"]:
        existing["exclude_reason"] += f"; {incoming['exclude_reason']}"

    if incoming["source_url"] not in existing["source_url"]:
        existing["source_url"] += f"; {incoming['source_url']}"


def merge_stations(radio_lineup, world_radio_map):
    merged = {}

    # RadioLineup is the preferred base source because it gives city + distance.
    for station in radio_lineup:
        station = strip_internal(station)
        merged[station["freq_mhz"]] = station

    # WorldRadioMap only fills missing freqs or enriches existing rows.
    for station in world_radio_map:
        station = strip_internal(station)
        freq = station["freq_mhz"]

        if freq not in merged:
            merged[freq] = station
        else:
            enrich_existing(merged[freq], station)

    final_rows = [merged[freq] for freq in sorted(merged.keys())]
    print(f"Final unique FM frequencies: {len(final_rows)}")
    return final_rows


def write_metadata_csv(stations):
    fieldnames = [
        "freq_mhz",
        "callsign",
        "station_name",
        "city",
        "hd_radio",
        "has_repeaters_or_boosters",
        "exclude_reason",
        "use_for_aoa",
        "source_url",
    ]

    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for station in stations:
            writer.writerow({key: station.get(key, "") for key in fieldnames})

    print(f"Old file overwritten. Wrote {len(stations)} stations to {OUTPUT_FILE}")


def main():
    radio_lineup = fetch_radio_lineup()
    world_radio_map = fetch_world_radio_map()
    stations = merge_stations(radio_lineup, world_radio_map)
    write_metadata_csv(stations)


if __name__ == "__main__":
    main()