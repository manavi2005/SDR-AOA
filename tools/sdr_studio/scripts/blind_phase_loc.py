#!/usr/bin/env python3
"""GPS-free receiver localization via the WRAPPED INTER-CHANNEL PHASE.

This is the method that actually works (unlike closest-approach/Doppler, which
are non-identifiable here). It uses only decoded aircraft positions + the measured
inter-channel phase dphi; it solves for the receiver R (and the array cal psi,off)
by matching the phase pattern K*cos(el)cos(az-psi)+off to the measurement. The
true receiver is used for SCORING ONLY. Re-run with CORRECT elevation geometry.
"""
import json, math, time, sys
import numpy as np

SP = "scratch"
TRUE = (41.88279, -87.64671, 276.0)
LAM = 299792458.0 / 1090e6
K = 2 * math.pi * 3.30 / LAM            # 75.38
REC = sys.argv[1] if len(sys.argv) > 1 else "dec14"

F = [r for r in json.load(open(f"{SP}/features.json")) if r["rec"] == REC]
F = [r for r in F if r.get("coh", 1) >= 0.5]
if len(F) > 5000:                      # keep runtime sane for dec8
    F = list(np.random.default_rng(3).choice(F, 5000, replace=False))
lat = np.array([r["lat"] for r in F]); lon = np.array([r["lon"] for r in F])
alt = np.array([r["alt"] for r in F]) * 0.3048
dphi = np.array([r["dphi"] for r in F])
w = np.clip(np.array([r["coh"] for r in F]), 0, 1)
lat0, lon0 = np.mean(lat), np.mean(lon); COSL = math.cos(math.radians(lat0))
def EN(la, lo): return ((lo - lon0) * 111320.0 * COSL, (la - lat0) * 110540.0)
e = (lon - lon0) * 111320.0 * COSL; n = (lat - lat0) * 110540.0; u = alt
TE, TN = EN(TRUE[0], TRUE[1]); RU = TRUE[2]
print(f"{REC}: {len(F)} msgs (coh>=0.5); true R at EN=({TE:.0f},{TN:.0f})")

PSI = np.radians(np.arange(0, 360, 3.0))
cosP, sinP = np.cos(PSI), np.sin(PSI)
def best_fit(Re, Rn, Ru=RU):
    de = e - Re; dn = n - Rn; du = u - Ru
    horiz = np.hypot(de, dn); r = np.hypot(horiz, du)
    cel = horiz / r                          # cos(el)
    az = np.arctan2(de, dn)
    A = cel * np.cos(az); B = cel * np.sin(az)
    # model(psi) = K*(A cos psi + B sin psi) + off ; circular fit over psi grid
    best = -1
    gA = K * A; gB = K * B
    for i in range(len(PSI)):
        g = gA * cosP[i] + gB * sinP[i]
        z = np.sum(w * np.exp(1j * (dphi - g)))      # off absorbed as phase(z)
        Rlen = np.abs(z) / np.sum(w)
        if Rlen > best: best = Rlen
    return best                                      # resultant length (1=perfect)

t0 = time.time()
# coarse grid
best = None
for Re in np.arange(TE - 20000, TE + 20001, 1500):
    for Rn in np.arange(TN - 20000, TN + 20001, 1500):
        Rl = best_fit(Re, Rn)
        if best is None or Rl > best[0]: best = (Rl, Re, Rn)
# refine
cE, cN = best[1], best[2]
for Re in np.arange(cE - 2000, cE + 2001, 250):
    for Rn in np.arange(cN - 2000, cN + 2001, 250):
        Rl = best_fit(Re, Rn)
        if Rl > best[0]: best = (Rl, Re, Rn)
Rl, Re, Rn = best
err = math.hypot(Re - TE, Rn - TN)
ll = (lat0 + Rn / 110540.0, lon0 + Re / (111320.0 * COSL))
resid_deg = math.degrees(math.sqrt(max(0, -2 * math.log(max(Rl, 1e-6)))))
print(f"phase localization: R=({ll[0]:.5f},{ll[1]:.5f})  ERROR={err:.0f} m  "
      f"(resultant {Rl:.3f}, ~resid {resid_deg:.0f} deg)  [{time.time()-t0:.0f}s]")

# landscape for figure: resultant length over a grid
gx = np.arange(TE - 15000, TE + 15001, 500)
gy = np.arange(TN - 15000, TN + 15001, 500)
Z = np.array([[best_fit(x, y) for x in gx] for y in gy])
# ridge anisotropy: width (km) of the >0.9*max band along E (through true N) and N (through true E)
iN0 = int(np.argmin(np.abs(gy - TN))); iE0 = int(np.argmin(np.abs(gx - TE)))
thr = 0.9 * Z.max()
eW = np.sum(Z[iN0, :] > thr) * (gx[1] - gx[0]) / 1000.0
nW = np.sum(Z[:, iE0] > thr) * (gy[1] - gy[0]) / 1000.0
print(f"ridge width >0.9*max:  East {eW:.1f} km   North {nW:.1f} km   (anisotropy {eW/max(nW,0.1):.1f}x)")
out = {"err_m": round(err, 0), "ll": [round(ll[0], 5), round(ll[1], 5)],
       "resultant": round(Rl, 3), "resid_deg": round(resid_deg, 0),
       "east_width_km": round(eW, 1), "north_width_km": round(nW, 1),
       "gx_km": [round((x - TE) / 1000, 2) for x in gx],
       "gy_km": [round((y - TN) / 1000, 2) for y in gy],
       "Z": [[round(float(v), 4) for v in row] for row in Z],
       "fix_km": [round((Re - TE) / 1000, 2), round((Rn - TN) / 1000, 2)],
       "n": len(F)}
json.dump(out, open(f"{SP}/phase_loc_{REC}.json", "w"))

import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"figure.facecolor": "#0c1218", "axes.facecolor": "#0f1620",
    "axes.edgecolor": "#2d4053", "text.color": "#dbe6f0", "axes.labelcolor": "#9fb2c4",
    "xtick.color": "#9fb2c4", "ytick.color": "#9fb2c4"})
fig, ax = plt.subplots(figsize=(9, 8))
im = ax.imshow(Z, origin="lower", extent=[gx[0]/1000-TE/1000, gx[-1]/1000-TE/1000,
               gy[0]/1000-TN/1000, gy[-1]/1000-TN/1000], aspect="equal", cmap="viridis")
ax.plot(0, 0, "*", color="#ef6f6f", ms=26, markeredgecolor="k", markeredgewidth=0.5, label="true receiver")
ax.plot((Re-TE)/1000, (Rn-TN)/1000, "P", color="#ffd166", ms=16, markeredgecolor="k",
        markeredgewidth=0.5, label=f"phase fix ({err:.0f} m)")
ax.set_xlabel("East error (km)"); ax.set_ylabel("North error (km)")
ax.set_title(f"{REC}: GPS-free receiver fix from wrapped phase — ridge East {eW:.0f} km vs North {nW:.0f} km")
ax.legend(loc="upper right", facecolor="#0f1620", edgecolor="#2d4053", labelcolor="#9fb2c4")
cb = fig.colorbar(im, ax=ax, fraction=0.046); cb.set_label("phase-match (resultant length)", color="#9fb2c4")
cb.ax.tick_params(colors="#9fb2c4")
fig.tight_layout()
figpath = f"wow/blind_phase_loc_{REC}.png"
fig.savefig(figpath, dpi=130, facecolor="#0c1218")
print(f"figure -> {figpath}")
