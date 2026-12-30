#!/usr/bin/env python3
"""Durable 6-panel board of the verified Discoveries, from discoveries.json."""
import json, math
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

D = json.load(open("static/data/discoveries.json"))
OUT = "wow/discoveries_board.png"
plt.rcParams.update({"figure.facecolor": "#0c1218", "axes.facecolor": "#0f1620",
    "axes.edgecolor": "#2d4053", "text.color": "#dbe6f0", "axes.labelcolor": "#9fb2c4",
    "xtick.color": "#9fb2c4", "ytick.color": "#9fb2c4", "font.size": 9, "axes.titlesize": 10})
CY, BL, AM, RD, GR, MU = "#4fd1c5", "#5aa9ff", "#f2b45b", "#ef6f6f", "#5fd38a", "#6b7f93"

fig = plt.figure(figsize=(15, 9))
fig.suptitle("A two-channel radio in a window — the physics it can see",
             fontsize=15, color="#dbe6f0", y=0.98)

# 1 HORIZON
ax = fig.add_subplot(2, 3, 1)
h = D["horizon"]
ax.scatter(h["scat_rng"], h["scat_alt"], s=3, c=MU, alpha=0.3, lw=0)
ax.plot(h["geo1"], h["geo_alt"], color=BL, lw=2, label="horizon k=1")
ax.plot(h["geo43"], h["geo_alt"], color=AM, lw=2, ls="--", label="horizon 4/3")
ax.scatter([f["rng"] for f in h["far"]], [f["alt"] for f in h["far"]], s=70,
           marker="*", c="#ffd166", edgecolor="k", lw=0.4, zorder=5, label="farthest")
ax.set_xlim(0, 460); ax.set_ylim(0, 46000)
ax.set_xlabel("slant range (km)"); ax.set_ylabel("altitude (ft)")
ax.set_title(f"Earth's curvature — {h['max_rng']:.0f} km max, {h['frac_above_horizon_pct']}% beyond horizon")
ax.legend(fontsize=7, facecolor="#0f1620", edgecolor="#2d4053", labelcolor="#9fb2c4")
ax.grid(color="#1b2836", lw=0.5)

# 2 AIRSPACE ROSE (polar)
ax = fig.add_subplot(2, 3, 2, projection="polar")
s = D["sky"]
th = np.radians(s["rose_az"])
ax.bar(th, s["rose_total"], width=np.radians(10), color=CY, alpha=0.8, edgecolor="#0a1018", lw=0.4)
ax.set_theta_zero_location("N"); ax.set_theta_direction(-1)
ax.set_xticks(np.radians([0, 90, 180, 270]))
ax.set_xticklabels(["N", "E", "S", "W"])
ax.set_title(f"Airspace shape — W/SW busy, SE/Lake void\n({s['west_tot']} W vs {s['downtown_tot']} SE detections)", pad=14)
ax.tick_params(colors="#9fb2c4"); ax.grid(color="#1b2836")

# 3 FLIGHT LEVELS (comb)
ax = fig.add_subplot(2, 3, 3)
L = D["levels"]
ax.bar(L["hist_x"], L["hist_y"], width=420, color=CY)
ax.set_xlabel("altitude (ft)"); ax.set_ylabel("aircraft")
ax.set_title(f"Invisible floors — {L['pct_on_fl']}% on exact 1000-ft levels")
ax.grid(color="#1b2836", lw=0.5)

# 4 JET STREAM (headliner)
ax = fig.add_subplot(2, 3, 4)
J = D["jetstream"]
ax.scatter(J["hdg"], J["gs"], s=30, c=BL, alpha=0.8, lw=0, label="cruisers")
ax.plot(J["curve_h"], J["curve_gs"], color="#ffd166", lw=2.5, label="wind fit")
ax.set_xlim(0, 360); ax.set_xlabel("aircraft heading (deg)"); ax.set_ylabel("ground speed (kt)")
ax.set_title(f"Jet stream from a window — {J['wind_kt']:.0f} kt FROM {J['wind_from']:.0f} deg (R2={J['r2']})")
ax.legend(fontsize=7, facecolor="#0f1620", edgecolor="#2d4053", labelcolor="#9fb2c4")
ax.grid(color="#1b2836", lw=0.5)

# 5 BLIND BASELINE
ax = fig.add_subplot(2, 3, 5)
b = D["baseline"]
ax.scatter(b["g"], b["phi"], s=3, c=BL, alpha=0.25, lw=0)
gx = np.array([min(b["g"]), max(b["g"])])
ax.plot(gx, gx * b["slope"], color="#ffd166", lw=2.5, label=f"slope=2πD/λ")
ax.set_xlabel("Δ[cos(el)·cos(az−ψ)]"); ax.set_ylabel("Δ phase (rad)")
ax.set_title(f"Blind baseline — {b['D_rec_m']:.2f} m vs {b['D_true_m']} m true ({b['err_pct']:+.0f}%)")
ax.legend(fontsize=7, facecolor="#0f1620", edgecolor="#2d4053", labelcolor="#9fb2c4")
ax.grid(color="#1b2836", lw=0.5)

# 6 CRYSTAL CENSUS
ax = fig.add_subplot(2, 3, 6)
c = D["census"]
ax.bar(c["hist_x"], c["hist_y"], width=(c["hist_x"][1]-c["hist_x"][0])*0.9, color=CY)
ax.set_xlabel("carrier offset (kHz)"); ax.set_ylabel("aircraft")
ax.set_title(f"RF fingerprints — {c['span_khz']} kHz spread, {c['n_iso']}/{c['n_ac']} ID-able by crystal")
ax.grid(color="#1b2836", lw=0.5)

fig.text(0.5, 0.005, "All panels MEASURED from two coherent 2-channel 1090 MHz recordings (Dec-8 & Dec-14, Chicago) · nothing simulated",
         ha="center", color="#6b7f93", fontsize=8)
fig.tight_layout(rect=[0, 0.02, 1, 0.96])
fig.savefig(OUT, dpi=130, facecolor="#0c1218")
import os
print(f"wrote {OUT} ({os.path.getsize(OUT)//1024} KB)")
