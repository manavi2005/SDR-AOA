#!/usr/bin/env python3
"""BLIND receiver self-localization (GPS-free) from aircraft geometry.

Uses ONLY decoded aircraft lat/lon/alt/t + the signal amplitude and carrier
offset. NEVER uses the receiver's known position, nor the az/el/rng/grng fields
(which were computed from the true receiver). The true receiver is used at the
very end for SCORING ONLY.

Two independent estimators:
  (1) Perpendicular intersection -- closest approach located by the amplitude
      peak (power ~ 1/r^2), then R must satisfy  hdg . (R - foot) = 0  for every
      track (R's along-track coord equals the aircraft's at closest approach).
  (2) Doppler NLS -- solve R so modeled range-rate rdot = v.(p-R)/|p-R| matches
      the measured carrier Doppler cf (per-aircraft crystal offset fit out).
"""
import json, math
import numpy as np
from scipy.optimize import minimize

SP = "scratch"
OUTFIG = "wow/blind_receiver_fix.png"
TRUE = (41.88279, -87.64671)          # receiver -- SCORING ONLY, never an input
FC_OVER_C = 1090e6 / 2.998e8          # 3.636 Hz per (m/s)

F = [r for r in json.load(open(f"{SP}/features.json")) if r["rec"] == "dec14"]
AC = {}
for r in F:
    AC.setdefault(r["ic"], []).append(r)
for k in AC:
    AC[k].sort(key=lambda r: r["t"])

# neutral local frame: origin = centroid of all aircraft fixes (NOT the receiver)
lat0 = np.mean([r["lat"] for r in F]); lon0 = np.mean([r["lon"] for r in F])
COSL = math.cos(math.radians(lat0))
def EN(lat, lon):
    return ((lon - lon0) * 111320.0 * COSL, (lat - lat0) * 110540.0)
def to_latlon(e, n):
    return (lat0 + n / 110540.0, lon0 + e / (111320.0 * COSL))
TE, TN = EN(*TRUE)

# ---- per-aircraft reduction: positions, straight-line velocity, amp, cf -------
tracks = []
for ic, rows in AC.items():
    if len(rows) < 10:
        continue
    t = np.array([r["t"] for r in rows])
    if t.max() - t.min() < 15:
        continue
    e = np.array([EN(r["lat"], r["lon"])[0] for r in rows])
    n = np.array([EN(r["lat"], r["lon"])[1] for r in rows])
    u = np.array([r["alt"] for r in rows]) * 0.3048
    amp = np.array([r["amp"] for r in rows])
    cf = np.array([r["cf"] for r in rows])
    coh = np.array([r.get("coh", 1.0) for r in rows])
    # constant velocity from linear fit (m/s)
    ve = np.polyfit(t, e, 1)[0]; vn = np.polyfit(t, n, 1)[0]; vu = np.polyfit(t, u, 1)[0]
    straight = (np.std(e - np.polyval(np.polyfit(t, e, 1), t)) +
                np.std(n - np.polyval(np.polyfit(t, n, 1), t)))
    speed = math.hypot(ve, vn)
    if speed < 30 or straight > 1500:
        continue
    cf_swing = float(np.percentile(cf, 90) - np.percentile(cf, 10))   # blind "closeness" proxy
    tracks.append(dict(ic=ic, t=t, e=e, n=n, u=u, amp=amp, cf=cf, coh=coh,
                       ve=ve, vn=vn, vu=vu, speed=speed, swing=cf_swing))
print(f"usable tracks: {len(tracks)} (of {len(AC)} aircraft)")

# ============================ METHOD 1: perpendicular =========================
# Closest approach via the Doppler-slope MAXIMUM: range-rate rdot(t) is an S-curve
# crossing 0 at closest approach, so cf(t) = b - (f/c)rdot is STEEPEST there. The
# steepest-cf time is an unbiased, b_ac-independent closest-approach detector
# (far better than the aspect/multipath-corrupted amplitude peak). Weight each
# track's constraint by its cf swing (close passes carry sharper feet).
A_rows, b_rows, w_rows, feet = [], [], [], []
for tr in tracks:
    cf = tr["cf"]; t = tr["t"]
    if len(cf) < 10 or tr["swing"] < 400:           # need a real close pass
        continue
    # smooth cf, numerical derivative vs time, pick |d cf/dt| max (interior)
    sm = np.convolve(cf, np.ones(3) / 3, mode="same")
    dcf = np.gradient(sm, t)
    k = int(np.argmax(np.abs(dcf[2:-2])) + 2)       # avoid edge artefacts
    fe, fn = tr["e"][k], tr["n"][k]                 # closest-approach position (foot)
    h = math.hypot(tr["ve"], tr["vn"])
    he, hn = tr["ve"] / h, tr["vn"] / h
    w = min(tr["swing"] / 1000.0, 5.0)              # weight by closeness
    A_rows.append([he * w, hn * w]); b_rows.append((he * fe + hn * fn) * w)
    w_rows.append(w); feet.append((fe, fn, he, hn, tr))
A = np.array(A_rows); b = np.array(b_rows)
R1 = np.linalg.lstsq(A, b, rcond=None)[0]
Au = np.array([[r[0] / w_rows[i], r[1] / w_rows[i]] for i, r in enumerate(A_rows)])
cond = np.linalg.cond(Au.T @ Au)
err1 = math.hypot(R1[0] - TE, R1[1] - TN)
ll1 = to_latlon(R1[0], R1[1])
print(f"M1 perpendicular: n={len(A)} tracks, cond={cond:.1f}, "
      f"R=({ll1[0]:.5f},{ll1[1]:.5f}), ERROR={err1:.0f} m")

# ============================ METHOD 2: Doppler NLS ===========================
# cf_i = b_ac - (f/c)*rdot_i(R).  Per-aircraft b_ac solved in closed form; fit R.
dop = [tr for tr in tracks if tr["swing"] > 300]     # passes with measurable Doppler
def sse(R):
    Re, Rn = R; Ru = 276.0                            # receiver height prior (rooftop)
    tot = 0.0
    for tr in dop:
        g = tr["coh"] >= 0.8                          # coherence gate (the speed-of-light lever)
        if g.sum() < 6:
            g = np.ones(len(tr["cf"]), bool)
        de = tr["e"][g] - Re; dn = tr["n"][g] - Rn; du = tr["u"][g] - Ru
        r = np.sqrt(de * de + dn * dn + du * du)
        rdot = (tr["ve"] * de + tr["vn"] * dn + tr["vu"] * du) / r
        model_wo_b = -FC_OVER_C * rdot
        b = np.median(tr["cf"][g] - model_wo_b)       # crystal offset (robust)
        res = tr["cf"][g] - (b + model_wo_b)
        tot += np.sum(res * res)
    return tot
# coarse grid then refine
best = None
for ge in np.arange(-60000, 60001, 2000):
    for gn in np.arange(-60000, 60001, 2000):
        s = sse((ge, gn))
        if best is None or s < best[0]:
            best = (s, ge, gn)
res = minimize(lambda R: sse(R), x0=[best[1], best[2]], method="Nelder-Mead",
               options=dict(xatol=1.0, fatol=1.0, maxiter=4000))
R2 = res.x
err2 = math.hypot(R2[0] - TE, R2[1] - TN)
ll2 = to_latlon(R2[0], R2[1])
print(f"M2 Doppler NLS : n={len(dop)} tracks, R=({ll2[0]:.5f},{ll2[1]:.5f}), ERROR={err2:.0f} m")

# ============================ FIGURE =========================================
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"figure.facecolor": "#0c1218", "axes.facecolor": "#0f1620",
    "axes.edgecolor": "#2d4053", "text.color": "#dbe6f0", "axes.labelcolor": "#9fb2c4",
    "xtick.color": "#9fb2c4", "ytick.color": "#9fb2c4", "font.size": 10})
fig, ax = plt.subplots(figsize=(10, 9))
for tr in tracks:
    ax.plot(tr["e"] / 1000, tr["n"] / 1000, color="#2d4053", lw=0.8, alpha=0.7, zorder=1)
# perpendicular lines through feet
for (fe, fn, he, hn, tr) in feet:
    # perpendicular direction = (-hn, he); draw a segment through foot
    pe, pn = -hn, he
    L = 70000
    ax.plot([(fe - pe * L) / 1000, (fe + pe * L) / 1000],
            [(fn - pn * L) / 1000, (fn + pn * L) / 1000],
            color="#4fd1c5", lw=0.6, alpha=0.35, zorder=2)
    ax.plot(fe / 1000, fn / 1000, "o", color="#ffd166", ms=4, zorder=4)
ax.plot(TE / 1000, TN / 1000, "*", color="#5fd38a", ms=26, zorder=6,
        markeredgecolor="k", markeredgewidth=0.5, label="true receiver")
ax.plot(R1[0] / 1000, R1[1] / 1000, "P", color="#5aa9ff", ms=16, zorder=6,
        markeredgecolor="k", markeredgewidth=0.5, label=f"perpendicular fix ({err1:.0f} m)")
ax.plot(R2[0] / 1000, R2[1] / 1000, "X", color="#ef6f6f", ms=15, zorder=6,
        markeredgecolor="k", markeredgewidth=0.5, label=f"Doppler fix ({err2:.0f} m)")
ax.set_xlabel("East (km, neutral origin)"); ax.set_ylabel("North (km, neutral origin)")
ax.set_title("GPS-free receiver self-fix — aircraft geometry only, never the receiver's position")
ax.legend(loc="upper right", facecolor="#0f1620", edgecolor="#2d4053", labelcolor="#9fb2c4", fontsize=10)
ax.set_xlim(TE / 1000 - 30, TE / 1000 + 30); ax.set_ylim(TN / 1000 - 30, TN / 1000 + 30)
ax.set_aspect("equal"); ax.grid(color="#1b2836", lw=0.4)
fig.tight_layout(); fig.savefig(OUTFIG, dpi=130, facecolor="#0c1218")
import os
print(f"figure -> {OUTFIG} ({os.path.getsize(OUTFIG)//1024} KB)")

# ---- export for the lab -----------------------------------------------------
out = {
    "true_en": [round(TE, 1), round(TN, 1)],
    "perp": {"en": [round(R1[0], 1), round(R1[1], 1)], "err_m": round(err1, 0),
             "n": len(A), "cond": round(cond, 1), "ll": [round(ll1[0], 5), round(ll1[1], 5)]},
    "doppler": {"en": [round(R2[0], 1), round(R2[1], 1)], "err_m": round(err2, 0),
                "n": len(dop), "ll": [round(ll2[0], 5), round(ll2[1], 5)]},
    "tracks": [{"e": [round(float(x), 1) for x in tr["e"][::2]],
                "n": [round(float(x), 1) for x in tr["n"][::2]]} for tr in tracks],
    "feet": [{"e": round(fe, 1), "n": round(fn, 1), "he": round(he, 4), "hn": round(hn, 4)}
             for (fe, fn, he, hn, tr) in feet],
}
json.dump(out, open(f"{SP}/blind_fix.json", "w"))
print("wrote blind_fix.json")
