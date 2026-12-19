"""Manual AoA ground truth: pick 4 random stations, place a receiver between
them, and hand-compute the expected AoA for each.

Method (matches src/sil_receiver.cpp exactly):
  * baseline unit vector in ENU: b = (sin a, cos a, 0), a = baseline azimuth
    from true north (0=N, +90=E).
  * source direction unit vector for a station: s = (sin B, cos B, 0),
    where B = initial great-circle bearing from receiver to station.
  * projection p = b . s = cos(B - a)
  * expected theta = asin(p)          (angle off broadside, same convention
    as the C++ pipeline and the README formula theta = asin(dphi*lam/(2*pi*d)))
  * expected dphi = wrap(2*pi*d*p/lambda)
"""
import csv
import math
import random
import sys

R_EARTH = 6371000.0


def to_rad(x):
    return x * math.pi / 180.0


def initial_bearing_deg(lat1, lon1, lat2, lon2):
    """Initial great-circle bearing from point 1 to point 2, in degrees."""
    p1, l1, p2, l2 = map(to_rad, (lat1, lon1, lat2, lon2))
    dl = l2 - l1
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 180.0) % 360.0 - 180.0  # -> [-180,180)


def main(csv_path):
    rng = random.Random(20261218)
    with open(csv_path, newline="") as f:
        rows = [r for r in csv.DictReader(f)]
    rows = [r for r in rows if r.get("lat") and r.get("lon") and r["freq_mhz"]]
    picks = rng.sample(rows, 4)

    lats = [float(r["lat"]) for r in picks]
    lons = [float(r["lon"]) for r in picks]
    recv_lat, recv_lon = sum(lats) / 4.0, sum(lons) / 4.0  # centroid: inside the 4-station hull

    # baseline azimuth: random but reproducible
    alpha = round(rng.uniform(0, 360), 1)

    print(f"receiver: {recv_lat:.5f}, {recv_lon:.5f}")
    print(f"baseline azimuth (true north): {alpha} deg")
    print()
    print(f"{'callsign':10} {'freq_MHz':>9} {'dist_m':>9} {'B(deg)':>9} {'B-a':>8} "
          f"{'theta_expected':>14} {'dphi_expected':>13}")
    print("-" * 80)
    for r in picks:
        lat, lon = float(r["lat"]), float(r["lon"])
        B = initial_bearing_deg(recv_lat, recv_lon, lat, lon)
        freq = float(r["freq_mhz"])
        lam = 299792458.0 / (freq * 1e6)
        p = math.cos(to_rad(B - alpha))          # b . s projection
        theta = math.degrees(math.asin(p))
        d = 0.8318                                # antenna spacing (m)
        dphi = math.atan2(math.sin(2 * math.pi * d * p / lam),
                          math.cos(2 * math.pi * d * p / lam))  # wrapped
        # distance (haversine)
        dlat, dlon = to_rad(lat - recv_lat), to_rad(lon - recv_lon)
        a2 = math.sin(dlat/2)**2 + math.cos(to_rad(recv_lat))*math.cos(to_rad(lat))*math.sin(dlon/2)**2
        dist = 2 * R_EARTH * math.asin(math.sqrt(a2))
        print(f"{r['callsign']:10} {freq:9.1f} {dist:9.0f} {B:9.2f} {B-alpha:8.2f} "
              f"{theta:14.2f} {dphi:13.4f}")
    print()
    print(f"SIL command to run:")
    print(f"  ./output/geographic_sil_simulation.exe --lat {recv_lat:.5f} --lon {recv_lon:.5f} "
          f"--angle {alpha} --file data/shortcapture_100mHz.iq "
          f"--stations data/chicago_fm_station_metadata_erp.csv")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/chicago_fm_station_metadata_erp.csv")
