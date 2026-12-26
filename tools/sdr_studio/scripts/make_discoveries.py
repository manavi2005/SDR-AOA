#!/usr/bin/env python3
"""Precompute the Discoveries-lab dataset from the coherent-IQ feature table.
Writes static/data/discoveries.json. Deterministic (seeded)."""
import json, math, os
import numpy as np

SP = "scratch"
OUT = "static/data/discoveries.json"
rng = np.random.default_rng(7)

F = json.load(open(f"{SP}/features.json"))
LAM = 299792458.0 / 1090e6          # 0.27504 m
D_TRUE = 3.30                        # m  (12 lambda)
RX = (41.88279, -87.64671, 276.0)
RE_KM = 6371.0

# The stored el/rng in features.json carry a feet-as-meters elevation bug (el off
# ~8.6 deg). Recompute az/el/rng/grng correctly from lat/lon/alt + receiver so
# every panel uses true geometry. (az/grng were already fine; el/rng are fixed.)
_COSLAT = math.cos(math.radians(RX[0]))
def _geo(lat, lon, alt_ft):
    e = (lon - RX[1]) * 111320.0 * _COSLAT
    n = (lat - RX[0]) * 110540.0
    u = alt_ft * 0.3048 - RX[2]
    g = math.hypot(e, n)
    return ((math.degrees(math.atan2(e, n)) + 360) % 360,
            math.degrees(math.atan2(u, g)), g / 1000.0, math.hypot(g, u) / 1000.0)
for r in F:
    r["az"], r["el"], r["grng"], r["rng"] = _geo(r["lat"], r["lon"], r["alt"])

# self-cal re-fitted with CORRECT elevation (scripts/fit_and_fix.py)
_sc = json.load(open(f"{SP}/selfcal.json"))
SELFCAL = {k: dict(psi=v["baseline_az_deg"], off=v["offset_deg"]) for k, v in _sc.items()}

def by_ac(rows):
    d = {}
    for r in rows:
        d.setdefault((r["rec"], r["ic"]), []).append(r)
    for k in d:
        d[k].sort(key=lambda r: r["t"])
    return d

def bearing(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360

def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1); dl = math.radians(lon2 - lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * RE_KM * math.asin(math.sqrt(a))

dec8 = [r for r in F if r["rec"] == "dec8"]
dec14 = [r for r in F if r["rec"] == "dec14"]
AC = by_ac(F)
out = {"meta": {"lambda_m": LAM, "D_true_m": D_TRUE, "rx": RX,
                "n_msgs": len(F), "n_aircraft": len(AC),
                "n_dec8": len(dec8), "n_dec14": len(dec14)}}

# ---------------------------------------------------------------- 1. HORIZON
# Honest visual: raw (alt,rng) scatter under the LOS radio-horizon curves.
# We do NOT fit an effective R here (sparse high-altitude edge is under-sampled
# with only two short recordings and gives an unreliable slope); the precise
# R_eff comes from the adversarially-verified swarm agent. The striking, correct
# fact is that NO detection lies beyond the radio horizon and the farthest hug it.
alt = np.array([r["alt"] for r in F], float)
rngk = np.array([r["rng"] for r in F], float)
m = (alt > 200) & (alt < 46000) & (rngk > 0) & (rngk < 500)
alt, rngk = alt[m], rngk[m]
hg = np.linspace(100, 46000, 120)
geo1 = 3.57*(math.sqrt(RX[2]) + np.sqrt(hg*0.3048))      # k=1 geometric
geo43 = 4.12*(math.sqrt(RX[2]) + np.sqrt(hg*0.3048))     # k=4/3 standard refraction
# farthest few detections (should sit on/under the horizon curve)
order = np.argsort(rngk)[::-1][:5]
far = [{"rng": round(float(rngk[i]), 0), "alt": round(float(alt[i]), 0)} for i in order]
# fraction of detections ABOVE the k=4/3 horizon (should be ~0 => nothing seen past the horizon)
hz43 = 4.12*(math.sqrt(RX[2]) + np.sqrt(alt*0.3048))
frac_above = float(np.mean(rngk > hz43))
idx = rng.choice(len(alt), size=min(2500, len(alt)), replace=False)
out["horizon"] = {
    "scat_alt": [round(float(x), 0) for x in alt[idx]],
    "scat_rng": [round(float(x), 1) for x in rngk[idx]],
    "geo_alt": [round(float(x), 0) for x in hg.tolist()],
    "geo1": [round(float(x), 1) for x in geo1.tolist()],
    "geo43": [round(float(x), 1) for x in geo43.tolist()],
    "far": far, "max_rng": round(float(rngk.max()), 0),
    "frac_above_horizon_pct": round(frac_above*100, 2),
    "n": int(len(alt)),
}

# ---------------------------------------------------------------- 2. SKY SHADOW
S = dec8
az = np.array([r["az"] for r in S], float)
elv = np.array([r["el"] for r in S], float)
coh = np.array([r["coh"] for r in S], float)
idx = rng.choice(len(az), size=min(3500, len(az)), replace=False)
# grazing (low-el) detections per azimuth bin -> the skyline bite
graz = elv < 4.0
nb = 36
binw = 360/nb
counts = np.zeros(nb)
tot = np.zeros(nb)
for a in az:
    tot[int(a//binw) % nb] += 1
for a in az[graz]:
    counts[int(a//binw) % nb] += 1
# towers (real coords) -> bearing from RX
towers = {"Willis Tower": (41.8789, -87.6359), "Chase Tower": (41.8820, -87.6300),
          "Aon Center": (41.8855, -87.6214)}
tw = [{"name": k, "az": round(bearing(RX[0], RX[1], v[0], v[1]), 1)} for k, v in towers.items()]
# grazing FRACTION per sector (fair: controls for how much traffic is in each
# sector) — downtown wedge (70-140) vs open west (230-310)
def wedge(lo, hi, arr):
    bins = sorted({int(a//binw) % nb for a in range(lo, hi, 5)})
    return float(arr[bins].sum())
dt_g, dt_t = wedge(70,140,counts), wedge(70,140,tot)
w_g,  w_t  = wedge(230,310,counts), wedge(230,310,tot)
dt_frac = dt_g/max(dt_t,1); w_frac = w_g/max(w_t,1)
out["sky"] = {
    "az": [round(float(x), 1) for x in az[idx]],
    "el": [round(float(x), 2) for x in elv[idx]],
    "coh": [round(float(x), 3) for x in coh[idx]],
    "rose_az": [round(i*binw + binw/2, 1) for i in range(nb)],
    "rose_count": [int(x) for x in counts],
    "rose_total": [int(x) for x in tot],
    "towers": tw,
    "downtown_graz": int(dt_g), "downtown_tot": int(dt_t), "downtown_frac_pct": round(dt_frac*100,1),
    "west_graz": int(w_g), "west_tot": int(w_t), "west_frac_pct": round(w_frac*100,1),
    "frac_ratio": round(w_frac/max(dt_frac,1e-6),1),
}

# ---------------------------------------------------------------- 3. FLIGHT LEVELS
ac_fl = []
for (rec, ic), rows in AC.items():
    a = np.array([r["alt"] for r in rows], float)
    if len(a) < 5 or np.median(a) < 4000:
        continue
    lats = np.array([r["lat"] for r in rows]); lons = np.array([r["lon"] for r in rows])
    if haversine_km(lats[0], lons[0], lats[-1], lons[-1]) < 0.5:
        continue
    # circular-mean heading over segments with enough spacing + straightness
    segs = []
    for i in range(len(rows)-1):
        if haversine_km(lats[i], lons[i], lats[i+1], lons[i+1]) > 0.2:
            segs.append(math.radians(bearing(lats[i], lons[i], lats[i+1], lons[i+1])))
    if not segs:
        continue
    S_ = np.mean(np.sin(segs)); C_ = np.mean(np.cos(segs))
    hdg = (math.degrees(math.atan2(S_, C_)) + 360) % 360
    straight = math.sqrt(S_*S_ + C_*C_)   # 1 = perfectly straight, ->0 = turning
    cruise = float(np.median(a))
    ac_fl.append({"fl": cruise, "hdg": hdg, "east": bool(hdg < 180), "straight": float(straight)})
alts = np.array([x["fl"] for x in ac_fl])
# % on exact thousand (within +-120 ft), among cruising (>=18000)
cr = alts >= 18000
on_fl = np.mean(np.abs(((alts[cr]+500) % 1000) - 500) < 120) if cr.sum() else 0
# hemispheric rule: east->odd thousand, west->even (straight cruisers only)
rule_ok = []
for x in ac_fl:
    if x["fl"] < 18000 or x["straight"] < 0.85: continue
    th = round(x["fl"]/1000)
    odd = th % 2 == 1
    rule_ok.append(odd == x["east"])
rule = float(np.mean(rule_ok)) if rule_ok else 0
hist, hedges = np.histogram(alts, bins=np.arange(0, 46000, 500))
out["levels"] = {
    "fl": [round(x["fl"], 0) for x in ac_fl],
    "east": [1 if x["east"] else 0 for x in ac_fl],
    "hist_x": [round(float((hedges[i]+hedges[i+1])/2), 0) for i in range(len(hist))],
    "hist_y": [int(x) for x in hist],
    "pct_on_fl": round(float(on_fl*100), 0),
    "pct_rule": round(float(rule*100), 0),
    "n_ac": len(ac_fl), "n_cruise": int(cr.sum()),
}

# ---------------------------------------------------------------- 4. BLIND BASELINE (dphi vs geometry)
# phi = (2pi D/lam) * g + const,  g = cos(el) cos(az-psi).  Within a contiguous
# run where each step's TRUE phase change < pi (|dg|<lam/2D ~0.018) we can unwrap
# phi, then a robust fit of phi_unwrapped vs g gives slope K = 2pi D/lam -> D,
# WITHOUT ever resolving the absolute 12-wavelength ambiguity. Coherence-gated.
def theil_sen(x, y, cap=4000):
    n = len(x); sl = []
    import itertools, random as _r
    pairs = list(itertools.combinations(range(n), 2))
    if len(pairs) > cap:
        _rng = np.random.default_rng(3); pairs = [pairs[i] for i in _rng.choice(len(pairs), cap, replace=False)]
    for i, j in pairs:
        if x[j] != x[i]:
            sl.append((y[j]-y[i])/(x[j]-x[i]))
    return float(np.median(sl)) if sl else float("nan")

Ks, spans, scat_g, scat_p = [], [], [], []
for (rec, ic), rows in AC.items():
    psi = math.radians(SELFCAL[rec]["psi"])
    t = np.array([r["t"] for r in rows]); ph = np.array([r["dphi"] for r in rows])
    el = np.radians([r["el"] for r in rows]); azr = np.radians([r["az"] for r in rows])
    co = np.array([r["coh"] for r in rows])
    g = np.cos(el) * np.cos(azr - psi)
    seg_g, seg_p, pu = [], [], ph[0]
    def flush():
        if len(seg_g) >= 6:
            gg = np.array(seg_g); pp = np.array(seg_p)
            if gg.max()-gg.min() > 0.06:
                K = theil_sen(gg, pp)
                if np.isfinite(K) and abs(K) < 160:
                    Ks.append(K); spans.append(float(gg.max()-gg.min()))
                    gc = gg - gg.mean(); pc = pp - pp.mean()
                    for a, b in zip(gc, pc): scat_g.append(float(a)); scat_p.append(float(b))
    for i in range(len(rows)):
        if i == 0:
            if co[i] > 0.6: seg_g=[g[i]]; seg_p=[ph[i]]; pu=ph[i]
            else: seg_g=[]; seg_p=[]
            continue
        dt = t[i]-t[i-1]; dg = g[i]-g[i-1]
        if co[i] > 0.6 and 0 < dt <= 3 and abs(dg) < 0.018 and seg_g:
            d = (ph[i]-ph[i-1] + math.pi) % (2*math.pi) - math.pi
            pu += d
            seg_g.append(g[i]); seg_p.append(pu)
        else:
            flush()
            if co[i] > 0.6: seg_g=[g[i]]; seg_p=[ph[i]]; pu=ph[i]
            else: seg_g=[]; seg_p=[]
    flush()
Ks = np.array(Ks); spans = np.array(spans)
slope = float(np.average(Ks, weights=spans)) if len(Ks) else float("nan")  # weighted by g-span
D_rec = abs(slope) * LAM / (2*math.pi)
sg = np.array(scat_g); sp = np.array(scat_p)
idx = rng.choice(len(sg), size=min(3000, len(sg)), replace=False) if len(sg) else np.array([], int)
out["baseline"] = {
    "g": [round(float(x), 4) for x in sg[idx]],
    "phi": [round(float(x), 3) for x in sp[idx]],
    "slope": round(slope, 1), "slope_true": round(2*math.pi*D_TRUE/LAM, 1),
    "D_rec_m": round(D_rec, 3), "D_true_m": D_TRUE,
    "err_pct": round((D_rec-D_TRUE)/D_TRUE*100, 1),
    "n_seg": int(len(Ks)), "n": int(len(sg)),
}

# ---------------------------------------------------------------- 5. CRYSTAL CENSUS (dec14)
# Per-aircraft MEDIAN carrier offset = that transponder's oscillator fingerprint
# (per-message cf jitters ~kHz, but the median is stable). Population + how many
# aircraft are uniquely identifiable by frequency alone.
cen = []
for (rec, ic), rows in AC.items():
    if rec != "dec14": continue
    cfv = np.array([r["cf"] for r in rows], float)
    cfv = cfv[np.isfinite(cfv)]
    if len(cfv) < 6: continue
    med = float(np.median(cfv))
    mad = float(np.median(np.abs(cfv - med)) * 1.4826)   # robust per-aircraft jitter
    cen.append({"ic": ic, "cf": med, "jit": mad, "n": int(len(cfv))})
cen.sort(key=lambda x: x["cf"])
meds = np.array([c["cf"] for c in cen])
jits = np.array([c["jit"] for c in cen])
# isolated = nearest-neighbour gap in median cf exceeds both aircraft's jitter
iso = 0
for i in range(len(cen)):
    gaps = []
    if i > 0: gaps.append(meds[i]-meds[i-1])
    if i < len(cen)-1: gaps.append(meds[i+1]-meds[i])
    if gaps and min(gaps) > max(jits[i], 50):
        iso += 1
hist_c, hedges_c = np.histogram(meds/1000.0, bins=24)   # kHz
out["census"] = {
    "cf": [round(c["cf"]/1000.0, 2) for c in cen],       # kHz
    "jit": [round(c["jit"]/1000.0, 3) for c in cen],     # kHz
    "ic": [c["ic"] for c in cen],
    "hist_x": [round(float((hedges_c[i]+hedges_c[i+1])/2), 1) for i in range(len(hist_c))],
    "hist_y": [int(x) for x in hist_c],
    "n_ac": len(cen), "n_iso": int(iso),
    "span_khz": round(float((meds.max()-meds.min())/1000.0), 1),
    "median_jit_hz": round(float(np.median(jits)), 0),
}

# ---------------------------------------------------------------- 6. JET STREAM
# Passive radiosonde: ground speed vs heading at cruise gives the wind. For a band
# of cruising aircraft, GS = TAS + W*cos(hdg - theta_to)  (tailwind component).
# Fit a + b*cos(hdg) + c*sin(hdg): TAS=a, W=hypot(b,c), wind-TO=atan2(c,b).
def haversine_m(la1, lo1, la2, lo2):
    return haversine_km(la1, lo1, la2, lo2) * 1000.0
jet = []
for (rec, ic), rows in AC.items():
    a = np.array([r["alt"] for r in rows], float)
    if len(rows) < 8: continue
    t = np.array([r["t"] for r in rows])
    if t.max() - t.min() < 20: continue
    # one velocity per aircraft from a global linear fit of local ENU vs time (smooth)
    e = (np.array([r["lon"] for r in rows]) - RX[1]) * 111320.0 * math.cos(math.radians(RX[0]))
    n = (np.array([r["lat"] for r in rows]) - RX[0]) * 110540.0
    ve = np.polyfit(t, e, 1)[0]; vn = np.polyfit(t, n, 1)[0]
    # straightness: residual of the linear fit vs path length
    res = np.std(e - np.polyval(np.polyfit(t, e, 1), t)) + np.std(n - np.polyval(np.polyfit(t, n, 1), t))
    spd = math.hypot(ve, vn)
    if spd < 1: continue
    gs = spd * 1.94384                                   # knots
    hdg = (math.degrees(math.atan2(ve, vn)) + 360) % 360
    cruise = float(np.median(a))
    if gs > 120 and res < 900:                           # straight-enough cruiser
        jet.append({"gs": gs, "hdg": hdg, "alt": cruise})
def fit_wind(items):
    if len(items) < 6: return None
    h = np.radians([x["hdg"] for x in items]); g = np.array([x["gs"] for x in items])
    A = np.vstack([np.ones_like(h), np.cos(h), np.sin(h)]).T
    coef, *_ = np.linalg.lstsq(A, g, rcond=None)
    tas, b, c = coef
    W = math.hypot(b, c); to = (math.degrees(math.atan2(c, b)) + 360) % 360
    frm = (to + 180) % 360
    pred = A @ coef; ss_res = np.sum((g-pred)**2); ss_tot = np.sum((g-g.mean())**2)
    r2 = 1 - ss_res/ss_tot if ss_tot > 0 else 0
    return {"tas": float(tas), "W": float(W), "from": float(frm), "r2": float(r2), "n": len(items)}
band = [x for x in jet if 30000 <= x["alt"] <= 38000]
wind = fit_wind(band)
# fitted sinusoid curve over heading
hh = list(range(0, 361, 5))
if wind:
    curve = [wind["tas"] + wind["W"]*math.cos(math.radians(h) - math.radians((wind["from"]+180) % 360)) for h in hh]
else:
    curve = []
out["jetstream"] = {
    "hdg": [round(x["hdg"], 1) for x in band],
    "gs": [round(x["gs"], 0) for x in band],
    "curve_h": hh, "curve_gs": [round(c, 0) for c in curve],
    "wind_kt": round(wind["W"], 0) if wind else None,
    "wind_from": round(wind["from"], 0) if wind else None,
    "tas_kt": round(wind["tas"], 0) if wind else None,
    "r2": round(wind["r2"], 2) if wind else None,
    "n": len(band),
}

# ------------------------------------------------- (bonus, not a panel) speed gun
# Kept for the record: the Doppler is buried under per-message cf jitter, so a
# simple pooled fit under-recovers the slope. Reported honestly in the writeup.
# cf is DOMINATED by each transponder's crystal offset (hundreds of kHz); Doppler
# is only ~kHz. Detrend PER AIRCRAFT. Radial velocity from a FITTED constant-
# velocity model projected on the line-of-sight (smooth; differentiating raw range
# adds noise that attenuates the slope via errors-in-variables).
def enu(lat, lon, alt_ft):
    e = (np.array(lon)-RX[1]) * 111320.0 * math.cos(math.radians(RX[0]))
    n = (np.array(lat)-RX[0]) * 110540.0
    u = np.array(alt_ft)*0.3048 - RX[2]
    return e, n, u
vr_all, dcf_all = [], []
for (rec, ic), rows in AC.items():
    if rec != "dec14": continue
    cfv = np.array([r["cf"] for r in rows], float)
    if np.all(np.isnan(cfv)) or len(rows) < 8: continue
    t = np.array([r["t"] for r in rows])
    e, n, u = enu([r["lat"] for r in rows], [r["lon"] for r in rows], [r["alt"] for r in rows])
    if t.max()-t.min() < 5: continue
    # fitted constant velocity (m/s)
    ve = np.polyfit(t, e, 1)[0]; vn = np.polyfit(t, n, 1)[0]; vu = np.polyfit(t, u, 1)[0]
    rngm = np.sqrt(e*e + n*n + u*u)
    los = np.vstack([e, n, u]) / rngm       # unit LOS rx->ac (columns)
    vr = ve*los[0] + vn*los[1] + vu*los[2]   # + = receding, smooth
    dcf = cfv - np.nanmedian(cfv)
    ok = np.isfinite(dcf) & np.isfinite(vr) & (np.abs(vr) < 400) & (np.abs(dcf) < 8000)
    for v, c in zip(vr[ok], dcf[ok]):
        vr_all.append(float(v)); dcf_all.append(float(c))
vr_all = np.array(vr_all); dcf_all = np.array(dcf_all)
# vr is now low-noise (fitted-velocity projection), while the cf residual carries
# large crystal/measurement jitter -> plain OLS (cf on vr) is unbiased; its y-noise
# does not attenuate the slope. Iterate with outlier trim.
inl = np.ones(len(vr_all), bool); sl = -3.6; intc = 0.0
for _ in range(3):
    A = np.vstack([vr_all[inl], np.ones(inl.sum())]).T
    coef, *_ = np.linalg.lstsq(A, dcf_all[inl], rcond=None)
    sl, intc = float(coef[0]), float(coef[1])
    res = dcf_all - (sl*vr_all + intc); inl = np.abs(res) < 2.5*np.std(res)
c_implied = -1090e6/sl if sl != 0 else 0
idx = rng.choice(len(vr_all), size=min(2500, len(vr_all)), replace=False)
out["speedgun"] = {
    "vr": [round(float(x), 1) for x in vr_all[idx]],
    "cf": [round(float(x), 0) for x in dcf_all[idx]],
    "slope": round(sl, 4), "intercept": round(intc, 1),
    "slope_textbook": round(-1090e6/2.998e8, 4),
    "c_implied": round(c_implied/1e6, 1), "c_true": 299.8,
    "n": int(len(vr_all)),
}

os.makedirs(os.path.dirname(OUT), exist_ok=True)
json.dump(out, open(OUT, "w"))
sz = os.path.getsize(OUT)/1024
print(f"wrote {OUT}  ({sz:.0f} KB)")
print(f"  HORIZON: max {out['horizon']['max_rng']} km; {out['horizon']['frac_above_horizon_pct']}% above k=4/3 horizon; farthest {out['horizon']['far'][:2]}; n={out['horizon']['n']}")
print(f"  SKY    : grazing fraction west {out['sky']['west_frac_pct']}% vs downtown {out['sky']['downtown_frac_pct']}% ({out['sky']['frac_ratio']}x); towers {[t['az'] for t in out['sky']['towers']]}")
print(f"  LEVELS : {out['levels']['pct_on_fl']}% on exact FL, {out['levels']['pct_rule']}% hemispheric rule ({out['levels']['n_cruise']} cruising)")
print(f"  BASELINE: recovered {out['baseline']['D_rec_m']} m vs {D_TRUE} (err {out['baseline']['err_pct']}%), slope {out['baseline']['slope']} (expect {out['baseline']['slope_true']}), segs={out['baseline']['n_seg']}")
print(f"  SPEEDGUN(bonus): slope {out['speedgun']['slope']} Hz/(m/s) vs textbook {out['speedgun']['slope_textbook']} (buried under cf jitter; not a panel)")
print(f"  CENSUS : {out['census']['n_ac']} aircraft, cf span {out['census']['span_khz']} kHz, median jitter {out['census']['median_jit_hz']} Hz, {out['census']['n_iso']} frequency-isolated")
j = out['jetstream']
print(f"  JETSTREAM: wind {j['wind_kt']} kt FROM {j['wind_from']} deg, TAS {j['tas_kt']} kt, R2 {j['r2']}, n={j['n']} (FL280-400)")
