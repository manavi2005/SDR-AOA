#!/usr/bin/env python3
"""Fix the feet-as-meters elevation bug across the Studio data, and re-fit the
self-cal with CORRECT elevation. Recomputes az/el/rng/grng from lat/lon/alt +
receiver everywhere; everything else (dphi, coh, cf, amp, meas, callsign...) is
left untouched. Prints old-vs-new self-cal residual."""
import json, math, os
import numpy as np

SP = "scratch"
REPO = "."
RX = (41.88279, -87.64671, 276.0)
LAM = 299792458.0 / 1090e6
D = 3.30
K = 2 * math.pi * D / LAM            # 2piD/lambda = 75.38
COSLAT = math.cos(math.radians(RX[0]))

def geo(lat, lon, alt_ft):
    e = (lon - RX[1]) * 111320.0 * COSLAT
    n = (lat - RX[0]) * 110540.0
    u = alt_ft * 0.3048 - RX[2]
    g = math.hypot(e, n)
    az = (math.degrees(math.atan2(e, n)) + 360) % 360
    el = math.degrees(math.atan2(u, g))
    return round(az, 2), round(el, 2), round(g / 1000.0, 2), round(math.hypot(g, u) / 1000.0, 2)

def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi

def fit_selfcal(az_deg, el_deg, dphi_rad):
    """Fit psi, const offset minimizing wrapped RMS of dphi - [K cos(el)cos(az-psi)+off]."""
    az = np.radians(az_deg); el = np.radians(el_deg); ph = np.array(dphi_rad)
    best = None
    for ps in np.arange(0, 360, 1.0):
        g = np.cos(el) * np.cos(az - math.radians(ps))
        model = K * g
        r = ph - model
        # optimal constant offset = circular mean of residual
        off = math.atan2(np.mean(np.sin(r)), np.mean(np.cos(r)))
        resid = wrap(r - off)
        rms = math.degrees(math.sqrt(np.mean(resid**2)))
        if best is None or rms < best[2]:
            best = (ps % 360, math.degrees(off), rms)
    return best  # psi_deg, off_deg, rms_deg

# ---- refit self-cal from features.json (has dphi + az; recompute el) --------
F = json.load(open(f"{SP}/features.json"))
OLD = {"dec14": (165.5, -160.6, 83.7), "dec8": (153.0, -121.8, 92.1)}
selfcal = {}
for rec in ("dec8", "dec14"):
    rows = [r for r in F if r["rec"] == rec]
    az = []; el = []; dp = []
    for r in rows:
        _, elc, _, _ = geo(r["lat"], r["lon"], r["alt"])
        az.append(r["az"]); el.append(elc); dp.append(r["dphi"])
    psi, off, rms = fit_selfcal(np.array(az), np.array(el), dp)
    # also compute residual under the OLD (buggy-el) model for reference wasn't stored; report new
    selfcal[rec] = {"D_lam": 12.0, "baseline_az_deg": round(psi, 1),
                    "offset_deg": round(off, 1), "residual_rms_deg": round(rms, 1)}
    print(f"{rec}: self-cal (CORRECT el)  psi={psi:.1f}  off={off:.1f}  residual={rms:.1f} deg "
          f"(old buggy-el residual {OLD[rec][2]})  n={len(rows)}")
json.dump(selfcal, open(f"{SP}/selfcal.json", "w"))

# ---- fix recording JSONs: recompute track az/el/rng/grng, update selfcal ----
for fn, rec in (("dec14.json", "dec14"), ("dec8.json", "dec8")):
    p = f"{REPO}/static/data/{fn}"
    d = json.load(open(p))
    nfix = 0
    for a in d.get("aircraft", []):
        for pt in a.get("track", []):
            if all(k in pt for k in ("lat", "lon", "alt")):
                az, el, gr, rn = geo(pt["lat"], pt["lon"], pt["alt"])
                pt["az"], pt["el"], pt["grng"], pt["rng"] = az, el, gr, rn
                nfix += 1
        # per-aircraft summary az/el if present
        if "az" in a and a.get("track"):
            mid = a["track"][len(a["track"]) // 2]
            if all(k in mid for k in ("lat", "lon", "alt")):
                a["az"], a["el"], a["grng"], a["rng"] = geo(mid["lat"], mid["lon"], mid["alt"])
    # surface tracks too (if present)
    for a in d.get("surface", []):
        for pt in a.get("track", []):
            if all(k in pt for k in ("lat", "lon")):
                az, el, gr, rn = geo(pt["lat"], pt["lon"], pt.get("alt", 0) or 0)
                pt["az"], pt["grng"], pt["rng"] = az, gr, rn
    d["selfcal"] = selfcal[rec]
    json.dump(d, open(p, "w"))
    print(f"fixed {fn}: {nfix} track points recomputed; selfcal -> {selfcal[rec]}")
print("done.")
