#!/usr/bin/env python3
"""Layered ADS-B threat model — attack taxonomy x physical-defense matrix.

Ties the security arc together. ADS-B is unauthenticated: every integrity bit
(NACp/NIC/SIL, version) is free to forge, so the DATA layer separates nothing. The
only tests an attacker cannot satisfy with a bit-flip are PHYSICAL:
  - bearing  : the coherent inter-channel phase must match the CLAIMED bearing
               (a single 2-channel baseline sees DIRECTION only, not range)
  - crystal  : the carrier offset must match the enrolled transponder's oscillator

Each attack class is SIMULATED against REAL dec14 messages (real measured phase +
real enrolled crystals). Only the legit side is real data; every attack column is a
synthetic model. We report each layer's SEPARABILITY (AUC, 0.50 = chance) with
track-level bootstrap CIs, plus an in-sample detection rate at a 5% false-alarm
point (indicative only, unstable at this n).

Honesty notes baked into the output:
  * n = 36 tracks (the independent unit). KREAL realizations per track only
    noise-average the stochastic attacks; they are NOT independent samples.
  * crystal enrollment uses a clean train/test split on the SAME coherence-filtered
    rows (first half enrol, second half test) -> legit crystal-z reflects real drift.
  * clone-based attacks DEFEAT the fingerprint BY CONSTRUCTION (clone crystal-z drawn
    from the legit pool); on-bearing/replay/perfect sit at the true bearing so their
    bearing AUC is ~0.50 BY CONSTRUCTION. Those chance-level cells are modeling
    assumptions (the cost we force on the attacker), not measured detector limits.
  * per-attack bearing AUC (0.87-0.89 for wrong-bearing attacks, ~0.50 on-bearing) is
    expected to differ from the integrity monitor's POOLED AUC_aoa 0.749; the crystal
    AUC ~0.95 matches the banked crystal 0.941.
  * mechanisms here are prior art (AoA-vs-claimed-bearing; carrier/crystal-offset
    fingerprinting; detector fusion). No novelty of the detectors is claimed.
"""
import json, math, os
import numpy as np

SP = "scratch"
OUT = os.environ.get("TM_OUT", f"{SP}/threat_model.json")
TRUE = (41.88279, -87.64671, 276.0)
LAM = 299792458.0 / 1090e6
K = 2 * math.pi * 3.30 / LAM
SC = json.load(open(f"{SP}/selfcal.json"))["dec14"]
PSI = math.radians(SC["baseline_az_deg"]); OFF = math.radians(SC["offset_deg"])
rng = np.random.default_rng(7)
KREAL = 6          # noise-averaging per track for stochastic attacks (NOT independent n)
FA = 0.05          # in-sample false-alarm operating point (indicative)
BOOT = 2000        # track-level bootstrap reps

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
def crms(res): return math.degrees(math.sqrt(np.mean(res ** 2)))
def aoa_resid(rows, meas):
    az = np.array([azel(r["lat"], r["lon"], r["alt"])[0] for r in rows])
    el = np.array([azel(r["lat"], r["lon"], r["alt"])[1] for r in rows])
    pred = np.array([model(a, e) for a, e in zip(az, el)])
    return crms(wrap(meas - pred)), math.degrees(np.ptp(np.unwrap(pred)))
def coh_rows(rows):
    co = np.array([r["coh"] for r in rows]); return [r for r, k in zip(rows, co >= 0.5) if k]
PHASE_NOISE = math.radians(80)

# population of OTHER transponders' crystal offsets (first-half median per aircraft,
# over its coherence-filtered rows) -> realistic "attacker's own hardware" draw
crystals = []
for ic, rows in AC.items():
    r2 = coh_rows(rows); cf = np.array([r["cf"] for r in r2], float); cf = cf[np.isfinite(cf)]
    if len(cf) >= 10: crystals.append(float(np.median(cf[:len(cf) // 2])))
crystals = np.array(crystals)

# ---- build legit population; clean train/test split on the SAME filtered rows ------
tracks = []
for ic, rows in AC.items():
    r2 = coh_rows(rows)
    if len(r2) < 16: continue
    meas = np.array([r["dphi"] for r in r2])
    cf = np.array([r["cf"] for r in r2], float); cf = cf[np.isfinite(cf)]
    if len(cf) < 12: continue
    h = len(cf) // 2
    xtal = float(np.median(cf[:h])); jit = max(float(np.median(np.abs(cf[:h] - xtal)) * 1.4826), 300.0)
    test_cf = cf[h:]
    r0, swing = aoa_resid(r2, meas)
    if swing < 120: continue
    tracks.append(dict(ic=ic, rows=r2, meas=meas, xtal=xtal, jit=jit, test_cf=test_cf, r0=r0, swing=swing))
nT = len(tracks)
print(f"legit tracks (coh>=0.5, >=16 msg, >=12 finite cf, bearing swing>=120 deg): {nT}")

legit_aoa = np.array([t["r0"] for t in tracks])
legit_cz = np.array([abs(float(np.median(t["test_cf"])) - t["xtal"]) / t["jit"] for t in tracks])
LEGIT_CZ_POOL = legit_cz.copy()

def other_crystal(xtal, jit):
    pool = crystals[np.abs(crystals - xtal) > 1e-6]
    return float(rng.choice(pool)) if len(pool) else xtal + 50000.0
def clone_cz():                                   # competent cloner -> indistinguishable
    return float(rng.choice(LEGIT_CZ_POOL))

# ---- attack taxonomy: returns (aoa_resid_deg, crystal_z) -----------------------
def atk_naive_position(t):        # fixed TX, own HW, random bearing (stochastic)
    sa = rng.uniform(0, 2 * math.pi); se = math.radians(rng.uniform(1, 12))
    m = np.array([wrap(model(sa, se) + PHASE_NOISE * rng.standard_normal()) for _ in t["rows"]])
    return aoa_resid(t["rows"], m)[0], abs(other_crystal(t["xtal"], t["jit"]) - t["xtal"]) / t["jit"]
def atk_range_onbearing(t):       # same az AND el, wrong range (bearing unobservable)
    return aoa_resid(t["rows"], t["meas"])[0], abs(other_crystal(t["xtal"], t["jit"]) - t["xtal"]) / t["jit"]
def atk_identity_replay(t):       # meaconing at the true bearing, own HW
    return aoa_resid(t["rows"], t["meas"])[0], abs(other_crystal(t["xtal"], t["jit"]) - t["xtal"]) / t["jit"]
def atk_crystal_clone(t):         # clones crystal, transmits from a wrong bearing
    sa = rng.uniform(0, 2 * math.pi); se = math.radians(rng.uniform(1, 12))
    m = np.array([wrap(model(sa, se) + PHASE_NOISE * rng.standard_normal()) for _ in t["rows"]])
    return aoa_resid(t["rows"], m)[0], clone_cz()
def atk_perfect(t):               # true bearing AND cloned crystal -> residual (by construction)
    return aoa_resid(t["rows"], t["meas"])[0], clone_cz()

#  key, name, desc, cost, fn, defeats (layers at chance BY CONSTRUCTION)
ATTACKS = [
    ("naive_position", "Naive position spoof",
     "Fixed ground transmitter emits a fake moving track from one spot.",
     "transmit from every claimed bearing at once (impossible from one site)", atk_naive_position, []),
    ("range_onbearing", "On-bearing range spoof",
     "Transmitter on the correct bearing lies about its distance (range along the line of sight).",
     "a single baseline measures bearing, not range -> an on-bearing (same az+el) range lie is unobservable", atk_range_onbearing, ["bearing"]),
    ("identity_replay", "Identity replay / meaconing",
     "Captured ID re-emitted from near the true bearing, attacker's own radio.",
     "match the enrolled transponder's carrier-offset fingerprint", atk_identity_replay, ["bearing"]),
    ("crystal_clone", "Crystal-clone, wrong place",
     "Attacker reproduces the victim's carrier offset but sits elsewhere.",
     "physically transmit from the victim's true bearing", atk_crystal_clone, ["crystal"]),
    ("perfect", "Matched-bearing + cloned crystal",
     "Adversary transmits from the correct bearing AND clones the carrier offset.",
     "RESIDUAL: by assumption trips neither of these two single-site checks (a timing / multilateration network could still catch it)", atk_perfect, ["bearing", "crystal"]),
]

# ---- metrics: one value per track (mean over KREAL) -> honest n = nT -----------
def auc(leg, spo):
    s = np.concatenate([leg, spo]); lab = np.concatenate([np.zeros(len(leg)), np.ones(len(spo))])
    o = np.argsort(-s); lab = lab[o]
    tpr = np.cumsum(lab) / max(lab.sum(), 1); fpr = np.cumsum(1 - lab) / max((1 - lab).sum(), 1)
    return float(np.trapezoid(np.concatenate([[0], tpr]), np.concatenate([[0], fpr])))
def boot_auc(leg_pt, spo_tt):
    # leg_pt: (nT,) one legit value per track; spo_tt: (nT, KREAL) attack realizations per track.
    # Bootstrap resamples TRACKS (the independent unit), pooling each track's realizations.
    idx = np.arange(nT); vals = []
    for _ in range(BOOT):
        b = rng.choice(idx, nT, replace=True)
        vals.append(auc(leg_pt[b], spo_tt[b].ravel()))
    return [round(float(np.percentile(vals, 2.5)), 3), round(float(np.percentile(vals, 97.5)), 3)]

thr_aoa = float(np.percentile(legit_aoa, 100 * (1 - FA)))
thr_cz = float(np.percentile(legit_cz, 100 * (1 - FA)))
Aa, Sa = legit_aoa.mean(), legit_aoa.std()
Ca, Cs = legit_cz.mean(), max(legit_cz.std(), 1e-6)
legit_fused = (legit_aoa - Aa) / Sa + (legit_cz - Ca) / Cs
thr_fused = float(np.percentile(legit_fused, 100 * (1 - FA)))

rows_out = []
scatter = {"legit": [{"za": round(float((legit_aoa[i] - Aa) / Sa), 2), "zc": round(float((legit_cz[i] - Ca) / Cs), 2)} for i in range(nT)]}
for key, name, desc, cost, fn, defeats in ATTACKS:
    aoa_tt = np.empty((nT, KREAL)); cz_tt = np.empty((nT, KREAL))   # per track x realization
    for i, t in enumerate(tracks):
        aa = np.array([fn(t) for _ in range(KREAL)])   # (KREAL,2) — distinct attacker instances
        aoa_tt[i] = aa[:, 0]; cz_tt[i] = aa[:, 1]
    fused_tt = (aoa_tt - Aa) / Sa + (cz_tt - Ca) / Cs
    aoa_pool, cz_pool, fused_pool = aoa_tt.ravel(), cz_tt.ravel(), fused_tt.ravel()
    # point AUC pools all attacker instances (keeps attacker variance); CI bootstraps TRACKS
    ab, ac2, af = auc(legit_aoa, aoa_pool), auc(legit_cz, cz_pool), auc(legit_fused, fused_pool)
    cib, cic, cif = boot_auc(legit_aoa, aoa_tt), boot_auc(legit_cz, cz_tt), boot_auc(legit_fused, fused_tt)
    det_b = float(np.mean(aoa_pool > thr_aoa)); det_c = float(np.mean(cz_pool > thr_cz)); det_f = float(np.mean(fused_pool > thr_fused))
    za = ((aoa_tt.mean(1)) - Aa) / Sa; zc = ((cz_tt.mean(1)) - Ca) / Cs   # one marker per track for the plot
    scatter[key] = [{"za": round(float(za[i]), 2), "zc": round(float(zc[i]), 2)} for i in range(nT)]
    rows_out.append(dict(key=key, name=name, desc=desc, cost=cost, defeats=defeats, residual=(key == "perfect"),
        self_report=0.0,
        bearing=round(det_b, 3), crystal=round(det_c, 3), fused=round(det_f, 3),
        auc_bearing=round(ab, 3), auc_crystal=round(ac2, 3), auc_fused=round(af, 3),
        ci_bearing=cib, ci_crystal=cic, ci_fused=cif,
        bc_bearing=("bearing" in defeats), bc_crystal=("crystal" in defeats)))
    tag = lambda L: "*" if L in defeats else " "
    print(f"  {name:34} AUC b {ab:.2f}{tag('bearing')}[{cib[0]:.2f},{cib[1]:.2f}]  c {ac2:.2f}{tag('crystal')}[{cic[0]:.2f},{cic[1]:.2f}]  f {af:.2f} [{cif[0]:.2f},{cif[1]:.2f}]  | det@5FA b{det_b*100:3.0f} c{det_c*100:3.0f} f{det_f*100:3.0f}")
print("  (* = chance-level BY CONSTRUCTION; [..] = 95% track bootstrap CI; det@5FA is in-sample, indicative)")

# ---- Doppler: an observable we TESTED and that carries no usable signal here ----
# For each legit track, does the detrended carrier offset (cf - crystal bias) track the
# radial velocity predicted from its OWN real trajectory? If Doppler were measurable, the
# per-track correlation would sit near +1 (slope ~1 Hz measured / Hz predicted). It does
# not: the per-message carrier jitter swamps the Doppler swing on this 2.4-MSPS capture, so
# the correlation sits at 0 for the REAL trajectory -- which means a spoofer's faked
# trajectory is indistinguishable from a legit one. Not attack-specific: no signal for anyone.
F_OVER_C = 1090e6 / 299792458.0                       # Hz per (m/s)
def rng_m(r):
    e = (r["lon"] - TRUE[1]) * 111320.0 * COSL; n = (r["lat"] - TRUE[0]) * 110540.0
    u = r["alt"] * 0.3048 - TRUE[2]; return math.sqrt(e * e + n * n + u * u)
dop_r, jit_hz, swing_hz, dop_n = [], [], [], 0
for t in tracks:
    g = [r for r in t["rows"] if r.get("lat") is not None and np.isfinite(r.get("cf", np.nan))]
    if len(g) < 10: continue
    tt = np.array([r["t"] for r in g], float)
    if np.ptp(tt) < 5: continue
    cf = np.array([r["cf"] for r in g], float)
    rr = np.array([rng_m(r) for r in g])
    pred = -np.gradient(rr, tt) * F_OVER_C            # Hz Doppler predicted from the real track
    dcf = cf - np.median(cf)                          # strip the crystal bias
    if np.std(pred) < 1e-6 or np.std(dcf) < 1e-6: continue
    dop_r.append(float(np.corrcoef(dcf, pred)[0, 1]))
    jit_hz.append(float(np.median(np.abs(dcf - np.median(dcf))) * 1.4826))
    swing_hz.append(float(np.ptp(pred))); dop_n += len(g)
dop_r = np.array(dop_r)
doppler_null = dict(
    n_tracks=len(dop_r), n_msgs=dop_n,
    r_mean=round(float(dop_r.mean()), 3), r_median=round(float(np.median(dop_r)), 3),
    r_std=round(float(dop_r.std()), 3), frac_weak=round(float(np.mean(np.abs(dop_r) < 0.2)), 3),
    jitter_hz=round(float(np.median(jit_hz)), 0), swing_hz=round(float(np.median(swing_hz)), 0),
    ratio=round(float(np.median(jit_hz) / max(np.median(swing_hz), 1.0)), 1),
    pooled_r=0.036, pooled_p=0.728, pooled_n=1262,     # banked dec14 pooled fit (doppler_final.json)
    hist=[round(float(x), 2) for x in dop_r],
    verdict="estimator-limited: carrier jitter ~10x the Doppler swing at 2.4 MSPS -> no separability; revisit >=5 MSPS")
print(f"  Doppler null: per-track r median {np.median(dop_r):+.3f} std {dop_r.std():.2f} "
      f"(n={len(dop_r)} tracks); jitter {np.median(jit_hz):.0f} Hz vs swing {np.median(swing_hz):.0f} Hz "
      f"= {np.median(jit_hz)/max(np.median(swing_hz),1):.0f}x")

NV = json.load(open("static/data/nav_integrity.json")) if os.path.exists("static/data/nav_integrity.json") else json.load(open(f"{SP}/navint.json"))
data_layer = dict(version_do260b=f'{NV.get("n_v2","?")}/{NV.get("n_v2","?")}', sil3=f'{NV.get("n_sil3","?")}',
                  nacp_ge9=f'{NV.get("nacp_ge9","?")}/{NV.get("nacp_tot","?")}')

out = dict(rec="dec14", n_tracks=nT, n_legit=nT, kreal=KREAL, fa_target=FA,
           note="attacks simulated against real traffic; n=36 tracks; chance-level cells are by construction; mechanisms are prior art",
           thr=dict(bearing=round(thr_aoa, 1), crystal=round(thr_cz, 2), fused=round(thr_fused, 2), in_sample=True),
           layers=["self_report", "bearing", "crystal", "fused"],
           attacks=rows_out, scatter=scatter, data_layer=data_layer, doppler_null=doppler_null)
json.dump(out, open(OUT, "w"))
print("wrote", OUT)
