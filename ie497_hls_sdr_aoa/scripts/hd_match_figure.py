#!/usr/bin/env python3
"""hd_match_figure.py -- HD self-report vs FCC ground truth, for WLIT 93.9.

An HD Radio (NRSC-5) decode of WLIT 93.9 reports the station's own FCC facility ID and transmitter
coordinates. This figure cross-checks that self-report against this project's FCC metadata
(data/chicago_fm_station_metadata_erp.csv): facility ID is an exact match, and the broadcast
location lands ~24 m from the FCC-licensed transmitter site -- confirming the HD "Station location"
field is the transmitter position, which is exactly the per-station identity + ground truth the FM
AoA work lacked. Self-contained (hard-coded public FCC/HD values); needs numpy + matplotlib only.

Run from the project dir:  python scripts/hd_match_figure.py
"""
import argparse, math
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--out", default="research/figures/hd_match.png")
args = ap.parse_args()

# the two records (public FCC / HD data)
hd  = dict(name="LITE  /  “93.9 Lite FM”", fid="70042", lat=41.8787,   lon=-87.6356)    # decoded over HD
fcc = dict(name="WLIT-FM",                          fid="70042", lat=41.878917, lon=-87.635611)   # FCC metadata

# separation in metres (local tangent plane, centred on the FCC point)
mlat = 111320.0; mlon = 111320.0 * math.cos(math.radians(fcc["lat"]))


def xy(d):
    return ((d["lon"] - fcc["lon"]) * mlon, (d["lat"] - fcc["lat"]) * mlat)


hx, hy = xy(hd); fx, fy = xy(fcc)
wil = {"lat": 41.8789, "lon": -87.6359}; wx, wy = xy(wil)        # Willis Tower landmark
sep = math.hypot(hx - fx, hy - fy)

BLUE = "#1f6feb"; ORANGE = "#e8850c"; GREEN = "#16a34a"; GRAY = "#6b7280"; INK = "#111827"
fig = plt.figure(figsize=(13.2, 6.3)); fig.patch.set_facecolor("white")
gs = fig.add_gridspec(1, 2, width_ratios=[1.12, 1.0], wspace=0.16, left=0.04, right=0.97, top=0.80, bottom=0.09)

# ============ LEFT: the record match ============
ax = fig.add_subplot(gs[0, 0]); ax.axis("off"); ax.set_xlim(0, 1); ax.set_ylim(0, 1)
ax.text(0.0, 0.96, "WLIT 93.9 broadcast its own ID + location over HD Radio", fontsize=13.5, fontweight="bold", color=INK)
ax.text(0.0, 0.885, "…and both check out against the independent FCC licensing database", fontsize=10.5, color=GRAY)
cx_hd, cx_fc = 0.37, 0.78
ax.add_patch(FancyBboxPatch((cx_hd - 0.165, 0.775), 0.33, 0.055, boxstyle="round,pad=0.006", fc=ORANGE, ec="none", transform=ax.transAxes))
ax.text(cx_hd, 0.802, "Decoded from HD Radio", ha="center", va="center", fontsize=10, fontweight="bold", color="white")
ax.add_patch(FancyBboxPatch((cx_fc - 0.165, 0.775), 0.33, 0.055, boxstyle="round,pad=0.006", fc=BLUE, ec="none", transform=ax.transAxes))
ax.text(cx_fc, 0.802, "FCC metadata", ha="center", va="center", fontsize=10, fontweight="bold", color="white")
rows = [("Station", hd["name"], fcc["name"], True),
        ("FCC facility ID", hd["fid"], fcc["fid"], True),
        ("Latitude", f"{hd['lat']:.4f}°", f"{fcc['lat']:.6f}°", True),
        ("Longitude", f"{hd['lon']:.4f}°", f"{fcc['lon']:.6f}°", True)]
ys = [0.655, 0.515, 0.375, 0.235]
for (lab, a, b, ok), y in zip(rows, ys):
    ax.text(0.0, y, lab, fontsize=10.5, color=GRAY, va="center")
    ax.plot([0.0, 0.96], [y - 0.058, y - 0.058], color="#e5e7eb", lw=1, transform=ax.transAxes)
    ax.text(cx_hd, y, a, ha="center", va="center", fontsize=11, color=INK)
    ax.text(cx_fc, y, b, ha="center", va="center", fontsize=11, color=INK)
    ax.text(0.575, y, "✓", ha="center", va="center", fontsize=14, color=GREEN, fontweight="bold")
ax.text(0.0, 0.10, "facility ID 70042 → unambiguous station identity;   coordinates → the transmitter site.", fontsize=10, color=INK)
ax.text(0.0, 0.035, "Exactly the ground truth the FM angle-of-arrival work was missing.", fontsize=10, color=GRAY, style="italic")

# ============ RIGHT: same spot on the map ============
ax2 = fig.add_subplot(gs[0, 1]); ax2.set_facecolor("#f8fafc")
ax2.add_patch(Rectangle((wx - 34.5, wy - 34.5), 69, 69, fc="#e5e7eb", ec="#cbd5e1", lw=1, zorder=1))  # ~Willis footprint
ax2.text(wx, wy - 40, "Willis Tower footprint (~69 m)\n[downtown Loop landmark]", ha="center", va="top", fontsize=7.5, color=GRAY)
ax2.plot([fx, hx], [fy, hy], ls="--", color="#9ca3af", lw=1.4, zorder=2)
ax2.plot(wx, wy, marker="s", ms=9, color=GRAY, zorder=3)
ax2.scatter([fx], [fy], s=150, marker="o", color=BLUE, ec="white", lw=1.5, zorder=4, label="FCC licensed site")
ax2.scatter([hx], [hy], s=320, marker="*", color=ORANGE, ec="white", lw=1.2, zorder=5, label="HD self-reported")
ax2.annotate(f"{sep:.0f} m apart", ((fx + hx) / 2, (fy + hy) / 2), xytext=(14, 2), textcoords="offset points", fontsize=10.5, fontweight="bold", color=INK)
x0 = hx + 8; y0 = min(fy, hy, wy) - 18
ax2.plot([x0, x0 + 20], [y0, y0], color=INK, lw=2); ax2.text(x0 + 10, y0 + 2.2, "20 m", ha="center", fontsize=8, color=INK)
ax2.set_xlim(min(hx, fx, wx) - 30, max(hx, fx, wx) + 42); ax2.set_ylim(min(hy, fy, wy) - 30, max(hy, fy, wy) + 30)
ax2.set_aspect("equal"); ax2.set_xticks([]); ax2.set_yticks([])
ax2.set_title("Same transmitter site — downtown Chicago", fontsize=11.5, fontweight="bold", color=INK, pad=8)
ax2.legend(loc="upper left", fontsize=8.5, frameon=True, facecolor="white", edgecolor="#e5e7eb")
for s in ax2.spines.values():
    s.set_color("#e5e7eb")

fig.suptitle("A radio station broadcasts its own coordinates — and they land on the FCC transmitter site to ~24 m",
             fontsize=14.5, fontweight="bold", color=INK, y=0.955)
fig.savefig(args.out, dpi=170, facecolor="white"); print("saved", args.out, "  sep=%.1f m" % sep)
