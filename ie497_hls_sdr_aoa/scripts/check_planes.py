"""Independent check of `geo_sil --list-planes` against the station CSV's own
distance_mi / bearing_from_ref_deg columns.

usage: python scripts/check_planes.py <geo_sil exe> <stations.csv> <file> <lat> <lon> [radius_m=1000]
"""
import csv, math, subprocess, sys

exe, stations, iq, lat, lon = sys.argv[1:6]
R = float(sys.argv[6]) if len(sys.argv) > 6 else 1000.0

cmd = [exe, "--lat", lat, "--lon", lon, "--angle", "0", "--file", iq,
       "--stations", stations, "--radius", str(R), "--list-planes"]
out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.splitlines()
start = next(i for i, l in enumerate(out) if l.startswith("callsign,freq_mhz,wavelength_m"))
mine = {(r["callsign"], round(float(r["freq_mhz"]), 1)): r for r in csv.DictReader(out[start:])}

bad = missing = n_inside_exp = n_inside_got = 0
worst = 0.0
for r in csv.DictReader(open(stations, newline="", encoding="utf-8-sig")):
    key = (r["callsign"], round(float(r["freq_mhz"]), 1))
    m = mine.get(key)
    if not m:
        missing += 1
        continue
    b = math.radians(float(r["bearing_from_ref_deg"]))
    ex, ey = R * math.sin(b), R * math.cos(b)            # expected plane-wave center (east, north)
    err = math.hypot(float(m["edge_east_m"]) - ex, float(m["edge_north_m"]) - ey)
    worst = max(worst, err)
    # wavelength check: c / f
    lam = 299792458.0 / (float(r["freq_mhz"]) * 1e6)
    if abs(float(m["wavelength_m"]) - lam) > 1e-3 * lam or err > 0.012 * R:
        bad += 1
        print("MISMATCH", key, "edge err (m):", round(err, 2), "lambda:", m["wavelength_m"], "vs", round(lam, 3))
    inside_exp = float(r["distance_mi"]) * 1609.344 < R
    n_inside_exp += inside_exp
    n_inside_got += int(m["inside_radius"])
    if inside_exp != bool(int(m["inside_radius"])):
        bad += 1
        print("INSIDE FLAG MISMATCH", key)

print(f"compared {len(mine)} planes, not in output {missing}, mismatches {bad}")
print(f"worst edge-position error: {worst:.2f} m at R={R:.0f} m")
print(f"stations inside radius: expected {n_inside_exp}, got {n_inside_got}")
sys.exit(1 if bad else 0)