import csv, subprocess, sys
exe, stations, iq, lat, lon = sys.argv[1:6]
out = subprocess.run([exe, "--lat", lat, "--lon", lon, "--angle", "0", "--file", iq,
                      "--stations", stations, "--list-waves"],
                     capture_output=True, text=True, check=True).stdout.splitlines()
start = next(i for i, l in enumerate(out) if l.startswith("callsign,"))
mine = {(r["callsign"], round(float(r["freq_mhz"]), 1)): r
        for r in csv.DictReader(out[start:])}

errs, missing = [], 0
for r in csv.DictReader(open(stations, newline="", encoding="utf-8-sig")):
    m = mine.get((r["callsign"], round(float(r["freq_mhz"]), 1)))
    if not m:
        missing += 1
        continue
    dd = float(m["distance_mi"]) - float(r["distance_mi"])
    db = (float(m["bearing_deg"]) - float(r["bearing_from_ref_deg"]) + 180) % 360 - 180
    errs.append((abs(dd), abs(db), r["callsign"]))

print(f"compared {len(errs)}, not in sim output {missing}")
print("max dist err (mi):", max(e[0] for e in errs))
print("max bearing err (deg):", max(e[1] for e in errs))
for e in sorted(errs, reverse=True)[:5]:
    print("worst:", e)