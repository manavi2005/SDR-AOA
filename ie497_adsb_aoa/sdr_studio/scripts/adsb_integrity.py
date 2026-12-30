#!/usr/bin/env python3
"""Fused integrity monitor: coherent-AoA check + crystal-fingerprint check.

AoA check     : does measured inter-channel phase match the CLAIMED position?
                (catches a transmitter at the WRONG LOCATION)
Crystal check : does the carrier offset match the CLAIMED aircraft's enrolled
                oscillator? (catches the WRONG HARDWARE / a replayed identity)

Three attacker types show the two checks are complementary:
  A position spoof (fixed TX, own hardware)     -> AoA high, crystal high
  B identity replay (right bearing, own HW)     -> AoA low,  crystal high  (only crystal)
  C crystal-cloned spoof (wrong location)       -> AoA high, crystal low   (only AoA)
Fusing catches all three; each check alone misses one.
Real dec14 phase + enrolled crystals; attacks simulated.
"""
import json, math
import numpy as np

SP = "scratch"
TRUE = (41.88279, -87.64671, 276.0)
LAM = 299792458.0 / 1090e6
K = 2 * math.pi * 3.30 / LAM
SC = json.load(open(f"{SP}/selfcal.json"))["dec14"]
PSI = math.radians(SC["baseline_az_deg"]); OFF = math.radians(SC["offset_deg"])
rng = np.random.default_rng(5)

F = [r for r in json.load(open(f"{SP}/features.json")) if r["rec"] == "dec14"]
AC = {}
for r in F: AC.setdefault(r["ic"], []).append(r)
for k in AC: AC[k].sort(key=lambda r: r["t"])
COSL = math.cos(math.radians(TRUE[0]))
def azel(lat, lon, alt_ft):
    e = (lon - TRUE[1]) * 111320.0 * COSL; n = (lat - TRUE[0]) * 110540.0
    u = alt_ft * 0.3048 - TRUE[2]; g = math.hypot(e, n)
    return math.atan2(e, n), math.atan2(u, g)
def model(az, el): return K * math.cos(el) * math.cos(az - PSI) + OFF
def wrap(a): return (a + math.pi) % (2 * math.pi) - math.pi
def crms(res): return math.degrees(math.sqrt(np.mean(res**2)))

# enroll per-aircraft crystal offset (median cf) + jitter (robust)
enroll = {}
for ic, rows in AC.items():
    cf = np.array([r["cf"] for r in rows], float); cf = cf[np.isfinite(cf)]
    if len(cf) >= 6:
        med = float(np.median(cf)); jit = max(float(np.median(np.abs(cf - med)) * 1.4826), 300.0)
        enroll[ic] = (med, jit)
crystals = np.array([v[0] for v in enroll.values()])

def aoa_resid(rows, meas):
    az = np.array([azel(r["lat"], r["lon"], r["alt"])[0] for r in rows])
    el = np.array([azel(r["lat"], r["lon"], r["alt"])[1] for r in rows])
    pred = np.array([model(a, e) for a, e in zip(az, el)])
    return crms(wrap(meas - pred)), math.degrees(np.ptp(np.unwrap(pred)))

rows_rec = []   # (class, aoa_resid, crystal_z)
for ic, rows in AC.items():
    if ic not in enroll or len(rows) < 15: continue
    co = np.array([r["coh"] for r in rows]); keep = co >= 0.5
    if keep.sum() < 12: continue
    rows2 = [r for r, k in zip(rows, keep) if k]
    meas = np.array([r["dphi"] for r in rows2])
    cf = np.array([r["cf"] for r in rows2], float)
    xtal, jit = enroll[ic]
    r0, swing = aoa_resid(rows2, meas)
    if swing < 120: continue
    # LEGIT
    cz_legit = abs(float(np.median(cf)) - xtal) / jit
    rows_rec.append(("legit", r0, cz_legit))
    # attacker own-hardware crystal (a different real transponder)
    att = float(rng.choice(crystals[np.abs(crystals - xtal) > 3 * jit])) if np.any(np.abs(crystals - xtal) > 3 * jit) else xtal + 50000
    # A: position spoof (fixed TX, own HW)
    sa = rng.uniform(0, 2 * math.pi); se = math.radians(rng.uniform(1, 12))
    mspA = np.array([wrap(model(sa, se) + math.radians(80) * rng.standard_normal()) for _ in rows2])
    rA, _ = aoa_resid(rows2, mspA)
    rows_rec.append(("A position", rA, abs(att - xtal) / jit))
    # B: identity replay at the correct bearing (own HW) -> AoA looks legit
    mspB = np.array([wrap(m + math.radians(80) * rng.standard_normal() * 0.0) for m in meas])  # right bearing
    rB, _ = aoa_resid(rows2, meas)   # same geometry -> ~legit residual
    rows_rec.append(("B replay", rB, abs(att - xtal) / jit))
    # C: PERFECT crystal-clone spoof at the wrong location (defeats fingerprinting;
    # only the physical AoA, which the attacker cannot fake, catches it)
    sa2 = rng.uniform(0, 2 * math.pi); se2 = math.radians(rng.uniform(1, 12))
    mspC = np.array([wrap(model(sa2, se2) + math.radians(80) * rng.standard_normal()) for _ in rows2])
    rC, _ = aoa_resid(rows2, mspC)
    cf_clone = xtal + rng.normal(0, jit, len(rows2))     # replays X's crystal exactly
    rows_rec.append(("C cloned", rC, abs(float(np.median(cf_clone)) - xtal) / jit))

cls = np.array([r[0] for r in rows_rec]); aoa = np.array([r[1] for r in rows_rec]); cz = np.array([r[2] for r in rows_rec])
legit_m = cls == "legit"
# standardize by legit
za = (aoa - aoa[legit_m].mean()) / aoa[legit_m].std()
zc = (cz - cz[legit_m].mean()) / max(cz[legit_m].std(), 1e-6)
fused = za + zc
def auc(score):
    lab = (~legit_m).astype(float)            # 1 = spoof
    o = np.argsort(-score); l = lab[o]
    tpr = np.concatenate([[0], np.cumsum(l) / l.sum()]); fpr = np.concatenate([[0], np.cumsum(1 - l) / (1 - l).sum()])
    return float(np.trapezoid(tpr, fpr)), fpr, tpr
auc_a, fa_a, ta_a = auc(za); auc_c, _, _ = auc(zc); auc_f, fa_f, ta_f = auc(fused)
print(f"n: {legit_m.sum()} legit, {(~legit_m).sum()} spoof ({3} types)")
print(f"AUC  AoA-only     = {auc_a:.3f}")
print(f"AUC  crystal-only = {auc_c:.3f}")
print(f"AUC  FUSED        = {auc_f:.3f}")
for t in ["A position", "B replay", "C cloned"]:
    m = cls == t
    print(f"  {t:12}: median za {np.median(za[m]):+.1f}  zc {np.median(zc[m]):+.1f}")

import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"figure.facecolor": "#0c1218", "axes.facecolor": "#0f1620",
    "axes.edgecolor": "#2d4053", "text.color": "#dbe6f0", "axes.labelcolor": "#9fb2c4",
    "xtick.color": "#9fb2c4", "ytick.color": "#9fb2c4"})
fig, axs = plt.subplots(1, 2, figsize=(15, 6.5))
COLS = {"legit": "#5fd38a", "A position": "#ef6f6f", "B replay": "#f2b45b", "C cloned": "#5aa9ff"}
for t, c in COLS.items():
    m = cls == t
    axs[0].scatter(np.clip(za[m], -2, 14), np.clip(zc[m], -2, 30), s=34, c=c, alpha=0.8, label=t, lw=0)
axs[0].axvline(2, color="#6b7f93", ls="--", lw=1); axs[0].axhline(2, color="#6b7f93", ls="--", lw=1)
axs[0].set_xlabel("AoA mismatch (z)  →  wrong location"); axs[0].set_ylabel("crystal mismatch (z)  →  wrong hardware")
axs[0].set_title("Two independent checks — each spoof type trips at least one")
axs[0].legend(facecolor="#0f1620", labelcolor="#9fb2c4", fontsize=9)
axs[1].plot(fa_a, ta_a, color="#f2b45b", lw=2, label=f"AoA only (AUC {auc_a:.2f})")
_, fc, tc = auc(zc); axs[1].plot(fc, tc, color="#5aa9ff", lw=2, label=f"crystal only (AUC {auc_c:.2f})")
axs[1].plot(fa_f, ta_f, color="#4fd1c5", lw=3, label=f"FUSED (AUC {auc_f:.2f})")
axs[1].plot([0, 1], [0, 1], color="#6b7f93", ls="--", lw=1)
axs[1].set_xlabel("false-alarm rate"); axs[1].set_ylabel("detection rate"); axs[1].set_title("Fusion beats either check alone")
axs[1].legend(facecolor="#0f1620", labelcolor="#9fb2c4", fontsize=10)
fig.suptitle("Fused ADS-B integrity monitor: coherent AoA + transponder crystal (attacks simulated)", color="#dbe6f0", fontsize=13)
fig.tight_layout(rect=[0, 0, 1, 0.95])
fig.savefig("wow/integrity_monitor.png", dpi=130, facecolor="#0c1218")
json.dump({"auc_aoa": round(auc_a, 3), "auc_crystal": round(auc_c, 3), "auc_fused": round(auc_f, 3),
           "n_legit": int(legit_m.sum()), "n_spoof": int((~legit_m).sum()),
           "pts": [{"c": t, "za": round(float(za[i]), 2), "zc": round(float(zc[i]), 2)}
                   for i, t in enumerate(cls)],
           "roc_fused": {"fpr": [round(float(x), 3) for x in fa_f], "tpr": [round(float(x), 3) for x in ta_f]},
           "roc_aoa": {"fpr": [round(float(x), 3) for x in fa_a], "tpr": [round(float(x), 3) for x in ta_a]},
           "roc_crystal": {"fpr": [round(float(x), 3) for x in fc], "tpr": [round(float(x), 3) for x in tc]}},
          open("static/data/integrity.json", "w"))
print("figure -> wow/integrity_monitor.png ; data -> static/data/integrity.json")
