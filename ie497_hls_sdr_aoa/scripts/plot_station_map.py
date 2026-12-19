#!/usr/bin/env python
"""Plot FM transmitters on a geographic map (matplotlib + Natural Earth /
Census state data; no cartopy needed).

Layers:
  * state outlines (IL/IN/WI) from Census TIGER 1:500k shapefiles
  * Lake Michigan from Natural Earth 10m lakes
  * all FM transmitters (colored by frequency, sized by ERP)
  * convex hull of the highlighted stations
  * receiver + the two-element array baseline drawn as an RX0-RX1 line,
    with a true-north tick and an arc showing the baseline azimuth alpha
  * great-circle bearing lines + expected AoA labels for highlighted stations

Geo data lives in --geo-dir (default data/geo):
  cb_2024_us_state_500k.zip  (https://www2.census.gov/geo/tiger/GENZ2024/shp/)
  ne_10m_lakes.zip           (https://naciscdn.org/naturalearth/10m/physical/)
Run with --no-geo to skip the background layers.
"""
import argparse
import csv
import math
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import PathPatch
from matplotlib.path import Path

R_EARTH = 6371000.0

STATE_NAMES = {"Illinois", "Indiana", "Wisconsin", "Michigan"}
STATE_LABEL_POS = {  # fixed (lon, lat) label positions inside each state
    "Illinois": (-88.05, 41.78),
    "Wisconsin": (-88.05, 42.62),
}
LAKE_NAME = "Lake Michigan"


def to_rad(x):
    return x * math.pi / 180.0


def initial_bearing_deg(lat1, lon1, lat2, lon2):
    """Initial great-circle bearing, in degrees, in [-180, 180)."""
    p1, l1, p2, l2 = map(to_rad, (lat1, lon1, lat2, lon2))
    dl = l2 - l1
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 180.0) % 360.0 - 180.0


def haversine_m(lat1, lon1, lat2, lon2):
    dlat, dlon = to_rad(lat2 - lat1), to_rad(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(to_rad(lat1)) * math.cos(to_rad(lat2)) * math.sin(dlon / 2) ** 2)
    return 2 * R_EARTH * math.asin(math.sqrt(a))


def convex_hull(points):
    """Andrew's monotone chain. points: list of (lon, lat) -> hull in CCW order."""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def load_stations(csv_path):
    rows = []
    with open(csv_path, newline="") as f:
        for r in csv.DictReader(f):
            if not (r.get("lat") and r.get("lon") and r.get("freq_mhz")):
                continue
            rows.append({
                "callsign": r["callsign"].strip(),
                "freq_mhz": float(r["freq_mhz"]),
                "lat": float(r["lat"]),
                "lon": float(r["lon"]),
                "erp_kw": float(r["erp_kw"]) if r.get("erp_kw") else None,
                "use_for_aoa": r.get("use_for_aoa", "").strip().upper(),
            })
    return rows


# ---------------------------------------------------------------------------
# Geographic background (states + lakes) from shapefiles
# ---------------------------------------------------------------------------

def _shapefile_rings(shp_path):
    """Yield (name, [ring, ...]) for every polygon/multipolygon record."""
    import shapefile  # pyshp
    sf = shapefile.Reader(shp_path)
    name_field = None
    for f in [c.name for c in sf.fields[1:]]:
        if f.lower() in ("name", "state_name", "stname"):
            name_field = f
            break
    if name_field is None:
        name_field = sf.fields[1].name
    for rec in sf:
        shp = rec.shape
        # 5=polygon, 13=polygonZ, 25=multipolygon, 26=multipolygonZ (shp spec)
        if shp.shapeType not in (5, 13, 25, 26):
            continue
        pts = list(shp.points)
        parts = list(shp.parts)
        rings = []
        for i, st in enumerate(parts):
            en = parts[i + 1] if i + 1 < len(parts) else len(pts)
            ring = [(x, y) for x, y, *_ in pts[st:en]]
            if len(ring) >= 3:
                rings.append(ring)
        if rings:
            recobj = getattr(rec, "record", rec)
            d = recobj.as_dict() if hasattr(recobj, "as_dict") else {}
            yield d.get(name_field, ""), rings


def _rings_to_path(rings):
    verts, codes = [], []
    for ring in rings:
        closed = list(ring) + [ring[0]]
        verts.append(closed[0])
        codes.append(Path.MOVETO)
        for pt in closed[1:-1]:
            verts.append(pt)
            codes.append(Path.LINETO)
        verts.append(closed[-1])
        codes.append(Path.CLOSEPOLY)
    return Path(verts, codes)


def draw_geo(ax, geo_dir):
    """Draw state outlines + Lake Michigan behind the data. Returns True if any layer drawn."""
    drawn = False
    states_path = os.path.join(geo_dir, "cb_2024_us_state_500k.shp")
    lakes_path = os.path.join(geo_dir, "ne_10m_lakes.shp")
    if os.path.exists(states_path):
        for name, rings in _shapefile_rings(states_path):
            if name not in STATE_NAMES:
                continue
            patch = PathPatch(_rings_to_path(rings), facecolor="none",
                              edgecolor="dimgray", linewidth=0.9, zorder=0)
            ax.add_patch(patch)
            if name in STATE_LABEL_POS:
                lon, lat = STATE_LABEL_POS[name]
                ax.text(lon, lat, name, fontsize=11, color="dimgray", alpha=0.55,
                        style="italic", zorder=1, ha="center")
            drawn = True
    if os.path.exists(lakes_path):
        for name, rings in _shapefile_rings(lakes_path):
            if name != LAKE_NAME:
                continue
            patch = PathPatch(_rings_to_path(rings), facecolor="#9EC9E8",
                              edgecolor="#4A7FA5", linewidth=0.7, alpha=0.65,
                              zorder=1)
            ax.add_patch(patch)
            ax.text(-87.50, 42.12, "Lake Michigan", fontsize=9, color="#2F5D7A",
                    style="italic", alpha=0.9, zorder=2, ha="center", rotation=-70)
            drawn = True
    if not drawn:
        print(f"warning: no geo shapefiles found in {geo_dir} "
              f"(states: cb_2024_us_state_500k.*, lakes: ne_10m_lakes.*); "
              f"skipping background")
    return drawn


# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stations", default="data/chicago_fm_station_metadata_erp.csv")
    ap.add_argument("--receiver-lat", type=float, default=41.99705)
    ap.add_argument("--receiver-lon", type=float, default=-88.01226)
    ap.add_argument("--baseline-az", type=float, default=12.3,
                    help="array baseline azimuth from true north, deg")
    ap.add_argument("--spacing-m", type=float, default=0.8318)
    ap.add_argument("--highlight", default="WTBC-FM,WXAV,WERV-FM,WLKG",
                    help="comma-separated callsigns to emphasize")
    ap.add_argument("--geo-dir", default="data/geo")
    ap.add_argument("--no-geo", action="store_true", help="skip state/lake background")
    ap.add_argument("--out", default="output/plots/station_map.png")
    a = ap.parse_args()

    rows = load_stations(a.stations)
    hi_calls = {c.strip() for c in a.highlight.split(",") if c.strip()}
    hi = [r for r in rows if r["callsign"] in hi_calls]
    others = [r for r in rows if r["callsign"] not in hi_calls]

    fig, ax = plt.subplots(figsize=(12, 10), dpi=150)

    # --- geographic background ------------------------------------------------
    if not a.no_geo:
        draw_geo(ax, a.geo_dir)

    # --- all other stations: colored by frequency, sized by ERP ----------------
    freqs = [r["freq_mhz"] for r in others]
    sizes = [12 + 26 * (math.sqrt(r["erp_kw"]) if r["erp_kw"] else 0.3) for r in others]
    sc = ax.scatter([r["lon"] for r in others], [r["lat"] for r in others],
                    s=sizes, c=freqs, cmap="viridis", vmin=88, vmax=108,
                    alpha=0.75, edgecolors="k", linewidths=0.4,
                    zorder=5, label=f"FM transmitters ({len(others)})")

    # --- convex hull of highlighted stations ---------------------------------
    hull = convex_hull([(r["lon"], r["lat"]) for r in hi])
    if len(hull) >= 3:
        hull_pts = hull + [hull[0]]
        ax.fill([p[0] for p in hull_pts], [p[1] for p in hull_pts],
                color="crimson", alpha=0.08, zorder=2)
        ax.plot([p[0] for p in hull_pts], [p[1] for p in hull_pts],
                color="crimson", lw=1.0, ls="--", alpha=0.6, zorder=2)

    # --- bearing lines + labels from receiver to highlighted stations ---------
    for r in hi:
        B = initial_bearing_deg(a.receiver_lat, a.receiver_lon, r["lat"], r["lon"])
        dist = haversine_m(a.receiver_lat, a.receiver_lon, r["lat"], r["lon"])
        p = math.cos(to_rad(B - a.baseline_az))
        theta = math.degrees(math.asin(p))
        ax.plot([a.receiver_lon, r["lon"]], [a.receiver_lat, r["lat"]],
                color="navy", lw=0.9, ls=":", alpha=0.8, zorder=3)
        mid_lon = 0.5 * (a.receiver_lon + r["lon"])
        mid_lat = 0.5 * (a.receiver_lat + r["lat"])
        ax.annotate(f"B={B:+.1f}\nθ={theta:+.1f}\n{dist/1000:.0f} km",
                    xy=(mid_lon, mid_lat), fontsize=8, color="navy",
                    ha="center", va="center",
                    bbox=dict(boxstyle="round,pad=0.25", fc="white",
                              ec="navy", alpha=0.85), zorder=6)

    # --- highlighted stations ---------------------------------------------------
    ax.scatter([r["lon"] for r in hi], [r["lat"] for r in hi],
               s=110, marker="^", facecolor="crimson", edgecolor="k",
               linewidths=0.8, zorder=7,
               label=f"4 selected ({', '.join(sorted(hi_calls))})")
    for r in hi:
        ax.annotate(r["callsign"], (r["lon"], r["lat"]),
                    xytext=(6, 6), textcoords="offset points",
                    fontsize=9, fontweight="bold", zorder=8)

    # --- receiver + RX0-RX1 baseline (exaggerated for visibility) --------------
    mid_lat = 0.5 * (min(r["lat"] for r in rows) + max(r["lat"] for r in rows))
    cos_mid = math.cos(to_rad(mid_lat))

    def offset_lonlat(az_deg, r_lat_deg):
        """Map offset for r degrees at azimuth az (aspect-corrected)."""
        az = to_rad(az_deg)
        return r_lat_deg * math.sin(az) / cos_mid, r_lat_deg * math.cos(az)

    half = 0.275  # degrees; true baseline is 0.8318 m, drawn enlarged
    dx, dy = offset_lonlat(a.baseline_az, half)
    rx0 = (a.receiver_lon - dx, a.receiver_lat - dy)
    rx1 = (a.receiver_lon + dx, a.receiver_lat + dy)
    ax.plot([rx0[0], rx1[0]], [rx0[1], rx1[1]], color="green", lw=2.4,
            zorder=9, solid_capstyle="round")
    for pt, lab, off in ((rx0, "RX0", (-14, -14)), (rx1, "RX1", (8, 8))):
        ax.plot([pt[0]], [pt[1]], marker="s", ms=7, color="green",
                mec="k", mew=0.5, zorder=10)
        ax.annotate(lab, pt, xytext=off, textcoords="offset points",
                    fontsize=9, fontweight="bold", color="green", zorder=11)
    ax.scatter([a.receiver_lon], [a.receiver_lat], s=260, marker="*",
               facecolor="gold", edgecolor="k", linewidths=0.9, zorder=10,
               label=f"receiver ({a.receiver_lat:.5f}, {a.receiver_lon:.5f})")
    ax.annotate("receiver", (a.receiver_lon, a.receiver_lat),
                xytext=(-34, -20), textcoords="offset points",
                fontsize=9, fontweight="bold", zorder=11)

    # true-north reference tick + alpha arc between north and the baseline
    r_arc = 0.16
    ndx, ndy = offset_lonlat(90.0, r_arc)
    ax.plot([a.receiver_lon, a.receiver_lon + ndx],
            [a.receiver_lat, a.receiver_lat + ndy],
            color="k", lw=1.0, ls="--", alpha=0.7, zorder=9)
    ax.annotate("N", (a.receiver_lon + ndx, a.receiver_lat + ndy),
                xytext=(0, 5), textcoords="offset points", fontsize=9,
                fontweight="bold", ha="center", zorder=11)
    arc_pts = []
    t0, t1 = sorted((a.baseline_az, 90.0))
    for i in range(31):
        t = t0 + (t1 - t0) * i / 30.0
        adx, ady = offset_lonlat(t, r_arc)
        arc_pts.append((a.receiver_lon + adx, a.receiver_lat + ady))
    ax.plot([p[0] for p in arc_pts], [p[1] for p in arc_pts],
            color="green", lw=1.4, alpha=0.9, zorder=9)
    adx, ady = offset_lonlat(0.5 * (t0 + t1), 0.24)
    ax.annotate(f"α = {a.baseline_az:.1f}°",
                (a.receiver_lon + adx, a.receiver_lat + ady),
                fontsize=9, color="darkgreen", fontweight="bold", zorder=11,
                ha="center")
    ax.annotate(f"baseline (drawn exaggerated; true d = {a.spacing_m} m)",
                (rx1[0], rx1[1]), xytext=(10, -16), textcoords="offset points",
                fontsize=8, color="darkgreen", zorder=11)

    # --- axes -------------------------------------------------------------------
    lons = [r["lon"] for r in rows]
    lats = [r["lat"] for r in rows]
    ax.set_xlim(min(lons) - 0.08, max(lons) + 0.33)   # extra east: show Lake Michigan
    ax.set_ylim(min(lats) - 0.08, max(lats) + 0.13)
    ax.set_xlabel("Longitude (deg)")
    ax.set_ylabel("Latitude (deg)")
    ax.set_title("Chicago FM transmitters — SIL AoA geometry\n"
                 f"4-station hull + receiver at centroid; RX0-RX1 baseline α={a.baseline_az}° from true north\n"
                 f"θ = asin(cos(B−α)): expected AoA off broadside", fontsize=12)
    ax.set_aspect(1.0 / cos_mid)
    ax.grid(True, which="both", lw=0.4, alpha=0.5)

    cbar = fig.colorbar(sc, ax=ax, pad=0.02)
    cbar.set_label("Frequency (MHz)")
    handles = [
        Line2D([], [], color="green", lw=2.4, label="RX0–RX1 baseline (α from N)"),
    ]
    ax.legend(handles=handles, loc="lower right", fontsize=9, framealpha=0.9)

    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    fig.tight_layout()
    fig.savefig(a.out)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
