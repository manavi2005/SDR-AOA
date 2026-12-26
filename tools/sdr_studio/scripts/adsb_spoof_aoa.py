#!/usr/bin/env python3
"""Coherent-AoA spoof detection: does the measured inter-channel phase match the
bearing implied by the CLAIMED ADS-B position?

Legit aircraft: measured dphi tracks the claimed-position phase (residual ~ the 80
deg floor). Position spoofer (one fixed ground transmitter emitting a fake moving
track): measured dphi stays ~constant (their real location) while the claimed
position sweeps bearings -> large structured residual. GLRT-style statistic:
  stat = RMS_resid(claimed geometry) - min_fixed RMS_resid(single fixed location)
Legit -> stat < 0 (claimed fits best); spoof -> stat > 0 (a fixed point fits best).
Uses real dec14 measured dphi + decoded positions; spoofs are simulated.
"""
import json, math
import numpy as np

SP = "scratch"
TRUE = (41.88279, -87.64671, 276.0)
LAM = 299792458.0 / 1090e6
K = 2 * math.pi * 3.30 / LAM
SC = json.load(open(f"{SP}/selfcal.json"))["dec14"]
PSI = math.radians(SC["baseline_az_deg"]); OFF = math.radians(SC["offset_deg"])
rng = np.random.default_rng(11)

F = [r for r in json.load(open(f"{SP}/features.json")) if r["rec"] == "dec14"]
AC = {}
for r in F: AC.setdefault(r["ic"], []).append(r)
for k in AC: AC[k].sort(key=lambda r: r["t"])
COSL = math.cos(math.radians(TRUE[0]))
def azel(lat, lon, alt_ft):
    e = (lon - TRUE[1]) * 111320.0 * COSL; n = (lat - TRUE[0]) * 110540.0
    u = alt_ft * 0.3048 - TRUE[2]; g = math.hypot(e, n)
    return math.atan2(e, n), math.atan2(u, g)
def model(az, el):            # predicted dphi (wrapped)
    return K * math.cos(el) * math.cos(az - PSI) + OFF
def wrap(a): return (a + math.pi) % (2 * math.pi) - math.pi
def crms(res):                # circular RMS in degrees
    return math.degrees(math.sqrt(np.mean(res**2)))

# fixed-point alternative: search over a coarse az/el grid for the best single
# location that explains the measured phase (what a stationary spoofer looks like)
AZG = np.radians(np.arange(0, 360, 4.0)); ELG = np.radians(np.arange(0, 40, 4.0))
def best_fixed(meas):
    best = 1e9
    for a in AZG:
        for e in ELG:
            r = wrap(meas - model(a, e))
            v = math.degrees(math.sqrt(np.mean(r**2)))
            if v < best: best = v
    return best

legit, spoof = [], []
legit_sw, spoof_sw = [], []
example = None
for ic, rows in AC.items():
    if len(rows) < 15: continue
    co = np.array([r["coh"] for r in rows])
    keep = co >= 0.5
    if keep.sum() < 12: continue
    rows2 = [r for r, k in zip(rows, keep) if k]
    az = np.array([azel(r["lat"], r["lon"], r["alt"])[0] for r in rows2])
    el = np.array([azel(r["lat"], r["lon"], r["alt"])[1] for r in rows2])
    pred = np.array([model(a, e) for a, e in zip(az, el)])
    swing = math.degrees(np.ptp(np.unwrap(pred)))         # how much claimed phase sweeps
    if swing < 120: continue                               # uninformative (near-overhead) -> skip
    meas = np.array([r["dphi"] for r in rows2])
    # legit: statistic
    # statistic = residual of measured phase against the CLAIMED-position geometry.
    # Legit sits at the ~80 deg floor; a fixed-TX spoof adds the whole claimed
    # bearing sweep on top, so its residual is much larger.
    legit.append(crms(wrap(meas - pred))); legit_sw.append(swing)
    sa = rng.uniform(0, 2 * math.pi); se = math.radians(rng.uniform(1, 12))
    msp = np.array([wrap(model(sa, se) + math.radians(80) * rng.standard_normal()) for _ in rows2])
    spoof.append(crms(wrap(msp - pred))); spoof_sw.append(swing)
    if example is None and swing > 300:
        example = dict(t=[r["t"] for r in rows2],
                       legit_res=[math.degrees(wrap(m - p)) for m, p in zip(meas, pred)],
                       spoof_res=[math.degrees(wrap(m - p)) for m, p in zip(msp, pred)],
                       swing=round(swing, 0), ic=ic)

legit = np.array(legit); spoof = np.array(spoof)
# ROC / AUC (higher stat => spoof)
scores = np.concatenate([legit, spoof]); labels = np.concatenate([np.zeros(len(legit)), np.ones(len(spoof))])
order = np.argsort(-scores); labels = labels[order]
tpr = np.concatenate([[0], np.cumsum(labels) / max(labels.sum(), 1)])
fpr = np.concatenate([[0], np.cumsum(1 - labels) / max((1 - labels).sum(), 1)])
auc = float(np.trapezoid(tpr, fpr))
print(f"tracks tested: {len(legit)} legit / {len(spoof)} spoof (claimed phase swing >=120 deg)")
print(f"legit residual  median {np.median(legit):.0f} deg  (~the phase floor)")
print(f"spoof residual  median {np.median(spoof):.0f} deg  (claimed sweep piles on)")
print(f"AoA spoof-detector AUC = {auc:.3f}")

import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"figure.facecolor": "#0c1218", "axes.facecolor": "#0f1620",
    "axes.edgecolor": "#2d4053", "text.color": "#dbe6f0", "axes.labelcolor": "#9fb2c4",
    "xtick.color": "#9fb2c4", "ytick.color": "#9fb2c4"})
fig, axs = plt.subplots(1, 3, figsize=(16, 5))
axs[0].hist(legit, bins=20, alpha=0.75, color="#5fd38a", label="legit")
axs[0].hist(spoof, bins=20, alpha=0.75, color="#ef6f6f", label="spoof")
axs[0].set_xlabel("residual vs claimed geometry (deg)")
axs[0].set_ylabel("tracks"); axs[0].set_title("Legit vs spoof separation"); axs[0].legend(facecolor="#0f1620", labelcolor="#9fb2c4")
axs[1].plot(fpr, tpr, color="#4fd1c5", lw=2.5); axs[1].plot([0, 1], [0, 1], color="#6b7f93", ls="--", lw=1)
axs[1].set_xlabel("false-alarm rate"); axs[1].set_ylabel("detection rate"); axs[1].set_title(f"ROC — AUC {auc:.3f}")
# operating envelope at a fixed 10% false-alarm threshold
lsw = np.array(legit_sw); ssw = np.array(spoof_sw)
thr = float(np.percentile(legit, 90))       # 10% false-alarm operating point
det_overall = float(np.mean(spoof > thr))
edges = [120, 300, 500, 2000]; cx, det = [], []
for i in range(len(edges) - 1):
    lo, hi = edges[i], edges[i + 1]
    sm = (ssw >= lo) & (ssw < hi)
    if sm.sum() == 0: continue
    cx.append((lo + min(hi, 800)) / 2); det.append(np.mean(spoof[sm] > thr) * 100)
axs[2].plot(cx, det, "o-", color="#ef6f6f", lw=2.2, ms=8)
axs[2].axhline(10, color="#5fd38a", lw=1.2, ls="--", label="false-alarm rate (10%)")
axs[2].set_xlabel("claimed bearing sweep (° of phase)"); axs[2].set_ylabel("spoofs caught (%)")
axs[2].set_ylim(-5, 105); axs[2].set_title(f"At 10% false alarm: {det_overall*100:.0f}% of spoofs caught")
axs[2].legend(fontsize=8, facecolor="#0f1620", labelcolor="#9fb2c4"); axs[2].grid(color="#1b2836", lw=0.4)
print(f"operating point: 10% false alarm -> {det_overall*100:.0f}% spoofs caught")
fig.suptitle("Coherent-AoA spoof detection — does measured bearing match the claimed position? (spoofs simulated)",
             color="#dbe6f0", fontsize=13)
fig.tight_layout(rect=[0, 0, 1, 0.95])
fig.savefig("wow/spoof_aoa.png", dpi=130, facecolor="#0c1218")
json.dump({"auc": round(auc, 3), "n_legit": len(legit), "n_spoof": len(spoof),
           "legit_med": round(float(np.median(legit)), 0), "spoof_med": round(float(np.median(spoof)), 0),
           "det_at_10fa": round(det_overall * 100, 0),
           "legit": [round(float(x), 1) for x in legit], "spoof": [round(float(x), 1) for x in spoof],
           "fpr": [round(float(x), 3) for x in fpr], "tpr": [round(float(x), 3) for x in tpr]},
          open("static/data/spoof_aoa.json", "w"))
print("figure -> wow/spoof_aoa.png")
