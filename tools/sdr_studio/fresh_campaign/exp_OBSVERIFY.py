#!/usr/bin/env python3
"""
OBSVERIFY -- INDEPENDENT adversarial re-check of the observability-budget claim (hyp C4).
=========================================================================================
This is a from-scratch reimplementation.  It deliberately does NOT import the prior agent's
exp_OBS.py.  The ONLY shared code is vlib.az_el_from (the data-pipeline geometry primitive),
which this script cross-checks against its own ECEF->ENU before trusting it.

CORE CLAIM UNDER TEST (prior agent, hyp C4):
  (A) The Fisher information matrix of the 2-channel phase-model receiver inverse is only MILDLY
      conditioned: kappa(position Schur block) = 2.63 (dec8) / 8.67 (dec14), NOT catastrophic.
  (B) The weak (near-null) eigenvector points E-W / along range toward the WSW traffic.
  (C) ESS collapse: N~25k messages -> ~13 effective INDEPENDENT looks on the weak axis.
  (D) Budget error ~ ell*sigma/sqrt(looks) ~ 0.44-0.48 km, same order as empirical 0.74-0.91 km.
  (E) Negative controls null; synthetic multi-sector restores conditioning (kappa->~1.4).

INDEPENDENT METHOD CHOICES (to stress the claim):
  * FIM built by FINITE DIFFERENCE of the actual WGS84 phase model (move the receiver, recompute
    az/el, differentiate g = K cos(el) cos(az-psi)).  This does NOT use the prior's analytic
    -(K/R)[b-(b.u)u] formula at all -- an independent check of kappa.
  * kappa reported for the 2x2 position Schur block AND the full 4x4 FIM (profiling sensitivity).
  * kappa under three weightings (unit / coh / per-aircraft-balanced) -- fragility check.
  * SECTOR-RESTRICTION adversarial test: does the mild kappa survive dropping the wide-azimuth
    (possibly CPR-misdecoded) tail and keeping only the dominant WSW sector?
  * ESS recomputed with an independent participation-ratio definition.

Repro:  cd tools/sdr_studio/fresh_campaign && python3 exp_OBSVERIFY.py
Deterministic (seed 0).  Reads ../scripts/blindloc/features_rich.json.
"""
import os, sys, math, json
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
BL = os.path.join(HERE, "..", "scripts", "blindloc")
sys.path.insert(0, BL)
import vlib as V  # only az_el_from (cross-checked below) + constants

SEED = 0
np.random.seed(SEED)
FEAT = os.path.join(BL, "features_rich.json")
LAM = 299792458.0 / 1090e6
D_BASE = 3.30
K = 2.0 * math.pi * D_BASE / LAM
TLA, TLO, TAL = 41.88279, -87.64671, 276.0
FT2M = 0.3048
COHMIN = 0.5
MLAT = 111132.0
MLON = 111320.0 * math.cos(math.radians(TLA))


# ----------------------------------------------------------------- independent geometry
def my_ecef(lat, lon, alt):
    a = 6378137.0; e2 = 6.69437999014e-3
    la = np.radians(lat); lo = np.radians(lon)
    sl = np.sin(la); cl = np.cos(la)
    N = a / np.sqrt(1 - e2 * sl * sl)
    return ((N + alt) * cl * np.cos(lo), (N + alt) * cl * np.sin(lo), (N * (1 - e2) + alt) * sl)


def my_azel(rxlat, rxlon, rxalt, lat, lon, alt):
    """Fully independent az/el from a candidate receiver (vectorised)."""
    xr, yr, zr = my_ecef(np.array([rxlat]), np.array([rxlon]), np.array([rxalt]))
    xa, ya, za = my_ecef(lat, lon, alt)
    dx = xa - xr; dy = ya - yr; dz = za - zr
    la = math.radians(rxlat); lo = math.radians(rxlon)
    sla, cla, slo, clo = math.sin(la), math.cos(la), math.sin(lo), math.cos(lo)
    E = -slo * dx + clo * dy
    Nn = -sla * clo * dx - sla * slo * dy + cla * dz
    U = cla * clo * dx + cla * slo * dy + sla * dz
    return np.arctan2(E, Nn), np.arctan2(U, np.hypot(E, Nn))


# --------------------------------------------------------------------------- data
def load(rec, elmin=-2.0, elmax=90.0, rmin=1.0, rmax=300.0, azlo=None, azhi=None):
    D = json.load(open(FEAT))
    R = [r for r in D if r["rec"] == rec and r.get("dphi") is not None and r.get("lat") is not None
         and r.get("coh", 0) >= COHMIN and rmin <= r["rng_km"] <= rmax and elmin <= r["el"] <= elmax]
    lat = np.array([r["lat"] for r in R]); lon = np.array([r["lon"] for r in R])
    alt = np.array([r["alt"] for r in R]) * FT2M
    coh = np.array([r["coh"] for r in R]); ic = np.array([r["ic"] for r in R])
    dphi = np.array([r["dphi"] for r in R])
    if azlo is not None:
        az, _ = my_azel(TLA, TLO, TAL, lat, lon, alt); azd = np.degrees(az) % 360
        if azlo < azhi:
            m = (azd >= azlo) & (azd <= azhi)
        else:  # wrap
            m = (azd >= azlo) | (azd <= azhi)
        lat, lon, alt, coh, ic, dphi = lat[m], lon[m], alt[m], coh[m], ic[m], dphi[m]
    return dict(lat=lat, lon=lon, alt=alt, coh=coh, ic=ic, dphi=dphi, n=len(lat))


def wts(coh, ic, mode):
    if mode == "unit":
        w = np.ones_like(coh)
    elif mode == "coh":
        w = coh.copy()
    elif mode == "acbal":
        w = coh.copy()
        for a in np.unique(ic):
            m = ic == a; w[m] = w[m] / w[m].sum()
    return w / w.sum()


# --------------------------------------------------- FIM by FINITE DIFFERENCE (independent)
def phase_model(rxlat, rxlon, rxalt, lat, lon, alt, psi):
    az, el = my_azel(rxlat, rxlon, rxalt, lat, lon, alt)
    return K * np.cos(el) * np.cos(az - psi)


def jac_fd(d, psi, delta_m=1.0):
    """Columns: dg/dp_E, dg/dp_N (finite diff moving receiver), dg/dpsi (analytic), dg/dc=1.
    dp_E: shift receiver EAST by delta_m -> change lon.  dp_N: shift NORTH -> change lat."""
    lat, lon, alt = d["lat"], d["lon"], d["alt"]
    dlon = delta_m / MLON; dlat = delta_m / MLAT
    gEp = phase_model(TLA, TLO + dlon, TAL, lat, lon, alt, psi)
    gEm = phase_model(TLA, TLO - dlon, TAL, lat, lon, alt, psi)
    gNp = phase_model(TLA + dlat, TLO, TAL, lat, lon, alt, psi)
    gNm = phase_model(TLA - dlat, TLO, TAL, lat, lon, alt, psi)
    dE = (gEp - gEm) / (2 * delta_m)
    dN = (gNp - gNm) / (2 * delta_m)
    az, el = my_azel(TLA, TLO, TAL, lat, lon, alt)
    dpsi = K * np.cos(el) * np.sin(az - psi)
    dc = np.ones_like(dE)
    return np.stack([dE, dN, dpsi, dc], axis=1)


def gauge_psi(d, w, grid=1.0):
    az, el = my_azel(TLA, TLO, TAL, d["lat"], d["lon"], d["alt"]); ce = np.cos(el)
    best = (-1, 0.0)
    for p in np.arange(0, 360, grid):
        pr = math.radians(p)
        z = abs(np.sum(w * np.exp(1j * (d["dphi"] - K * ce * np.cos(az - pr)))))
        if z > best[0]:
            best = (z, pr)
    return best[1]


def fim(d, wmode="acbal", psi=None, jacfn=jac_fd):
    w = wts(d["coh"], d["ic"], wmode)
    if psi is None:
        psi = gauge_psi(d, w)
    J = jacfn(d, psi)
    F = (J * w[:, None]).T @ J
    A, B, C = F[:2, :2], F[:2, 2:], F[2:, 2:]
    Fpos = A - B @ np.linalg.solve(C, B.T)
    val, vec = np.linalg.eigh(Fpos)
    val = np.maximum(val, 1e-30)
    emin = vec[:, 0]
    bearing = math.degrees(math.atan2(emin[0], emin[1])) % 180.0
    kappa = float(val[1] / val[0])
    # full 4x4 condition number (scale-normalised: each column by its own RMS so units are comparable)
    sc = np.sqrt((F.diagonal()).clip(1e-30))
    Fn = F / np.outer(sc, sc)
    kfull = float(np.linalg.cond(Fn))
    return dict(psi=math.degrees(psi) % 360, kappa=kappa, kfull=kfull, bearing=bearing,
                lam=val, vec=vec, ml_weak=1 / math.sqrt(val[0]) / 1000, ml_strong=1 / math.sqrt(val[1]) / 1000,
                Fpos=Fpos, J=J, w=w)


# --------------------------------------------------------- independent ESS
def ess_participation(J, w, ic, axis):
    """Independent participation-ratio ESS of per-aircraft Fisher info along `axis`.
    Project the position gradient onto the nuisance-orthogonal complement first (so psi & c cannot
    absorb it), then per aircraft sum w*s^2, then ESS = (sum I)^2 / sum I^2."""
    Xn = J[:, 2:]; Wd = w[:, None]
    beta = np.linalg.solve((Xn * Wd).T @ Xn, (Xn * Wd).T @ J[:, :2])
    rpos = J[:, :2] - Xn @ beta
    s = rpos @ axis
    info = {}
    for a, wi, si in zip(ic, w, s):
        info[a] = info.get(a, 0.0) + wi * si * si
    I = np.array(list(info.values()))
    return float(I.sum() ** 2 / np.sum(I ** 2)) if np.sum(I ** 2) > 0 else 0.0


def icc_scalar(y, ic, w):
    gm = np.sum(w * y) / np.sum(w); btw = 0.0; wth = 0.0
    for a in np.unique(ic):
        m = ic == a; wm = w[m]
        if wm.sum() <= 0:
            continue
        mu = np.sum(wm * y[m]) / wm.sum()
        btw += wm.sum() * (mu - gm) ** 2
        wth += np.sum(wm * (y[m] - mu) ** 2)
    return float(btw / (btw + wth)) if (btw + wth) > 0 else 0.0


def residual_sigma(d, fb):
    az, el = my_azel(TLA, TLO, TAL, d["lat"], d["lon"], d["alt"])
    r = np.angle(np.exp(1j * (d["dphi"] - K * np.cos(el) * np.cos(az - math.radians(fb["psi"])))))
    return float(np.sqrt(np.mean(r ** 2)))


# ------------------------------------------------------------- synthetic geometry
def synth(kind, nac=120, per=200, seed=SEED):
    rng = np.random.default_rng(seed)
    lat = []; lon = []; alt = []; coh = []; ic = []
    for a in range(nac):
        if kind == "multi":
            az0 = rng.uniform(0, 360)
        elif kind == "single":
            az0 = math.degrees(rng.vonmises(math.radians(267.0), 3.4)) % 360
        elif kind == "two":
            az0 = (rng.choice([247.0, 67.0]) + rng.normal(0, 18)) % 360
        r0 = rng.uniform(20, 55); e0 = rng.uniform(1.5, 9.0)
        for _ in range(per):
            aaz = az0 + rng.normal(0, 3.0); arng = r0 + rng.normal(0, 2.0)
            ael = max(0.3, e0 + rng.normal(0, 0.5))
            ce = math.cos(math.radians(ael))
            E = arng * 1000 * ce * math.sin(math.radians(aaz))
            N = arng * 1000 * ce * math.cos(math.radians(aaz))
            U = arng * 1000 * math.sin(math.radians(ael))
            lat.append(TLA + N / MLAT); lon.append(TLO + E / MLON); alt.append(TAL + U)
            coh.append(rng.uniform(0.6, 0.99)); ic.append(f"s{a:03d}")
    d = dict(lat=np.array(lat), lon=np.array(lon), alt=np.array(alt),
             coh=np.array(coh), ic=np.array(ic), n=len(lat))
    az, el = my_azel(TLA, TLO, TAL, d["lat"], d["lon"], d["alt"])
    d["dphi"] = np.angle(np.exp(1j * (K * np.cos(el) * np.cos(az - math.radians(90.0)) + rng.normal(0, 0.3, d["n"]))))
    return d


# ================================================================================ main
def main():
    results = {}
    print("=" * 94)
    print("OBSVERIFY -- INDEPENDENT re-check of observability budget (hyp C4).  FIM via finite-diff.")
    print("=" * 94)

    # 0. geometry cross-check
    d0 = load("dec8")
    az_mine, el_mine = my_azel(TLA, TLO, TAL, d0["lat"][:500], d0["lon"][:500], d0["alt"][:500])
    az_v, el_v = V.az_el_from(TLA, TLO, TAL, d0["lat"][:500], d0["lon"][:500], d0["alt"][:500])
    print(f"[geom check] my az/el vs vlib: max |daz|={np.max(np.abs(np.degrees(az_mine-az_v))):.2e} deg, "
          f"max |del|={np.max(np.abs(np.degrees(el_mine-el_v))):.2e} deg")

    # 0b. finite-diff vs analytic Jacobian cross-check (on dec8, psi=150 deg)
    psi_t = math.radians(150.0)
    Jfd = jac_fd(d0, psi_t)
    # prior-agent analytic form, reimplemented here to compare
    az, el = my_azel(TLA, TLO, TAL, d0["lat"], d0["lon"], d0["alt"])
    e = (d0["lon"] - TLO) * MLON; n = (d0["lat"] - TLA) * MLAT; u = d0["alt"] - TAL
    Rr = np.sqrt(e * e + n * n + u * u); ce = np.cos(el); bu = ce * np.cos(az - psi_t)
    dE_an = -(K / Rr) * (math.sin(psi_t) - bu * ce * np.sin(az))
    dN_an = -(K / Rr) * (math.cos(psi_t) - bu * ce * np.cos(az))
    rel = np.abs(Jfd[:, 0] - dE_an) / (np.abs(dE_an) + 1e-9)
    print(f"[jac check]  FD vs analytic dE: median rel err {np.median(rel)*100:.2f}%, "
          f"corr {np.corrcoef(Jfd[:,0], dE_an)[0,1]:.5f}; dN corr {np.corrcoef(Jfd[:,1], dN_an)[0,1]:.5f}")

    # 1. main FIM per session (finite-diff), acbal weighting
    print("\n" + "-" * 94)
    print("(A/B) FIM CONDITIONING via FINITE-DIFFERENCE Jacobian (acbal weighting):")
    for rec in ("dec8", "dec14"):
        d = load(rec)
        fb = fim(d, "acbal")
        sig = residual_sigma(d, fb)
        g = K * np.cos(my_azel(TLA, TLO, TAL, d["lat"], d["lon"], d["alt"])[1]) * \
            np.cos(my_azel(TLA, TLO, TAL, d["lat"], d["lon"], d["alt"])[0] - math.radians(fb["psi"]))
        rho = icc_scalar(g, d["ic"], fb["w"])
        essw = ess_participation(fb["J"], fb["w"], d["ic"], fb["vec"][:, 0])
        esss = ess_participation(fb["J"], fb["w"], d["ic"], fb["vec"][:, 1])
        err_pred = fb["ml_weak"] * sig / math.sqrt(max(essw, 1e-9))
        err_naive = fb["ml_weak"] * sig / math.sqrt(d["n"])
        results[rec] = dict(kappa=fb["kappa"], kfull=fb["kfull"], bearing=fb["bearing"],
                            ml_weak=fb["ml_weak"], ml_strong=fb["ml_strong"], psi=fb["psi"],
                            icc=rho, ess_weak=essw, ess_strong=esss, sigma_deg=math.degrees(sig),
                            err_pred_km=err_pred, err_naive_m=err_naive * 1000, n=d["n"],
                            nac=len(np.unique(d["ic"])))
        print(f"  {rec}: N={d['n']} ac={len(np.unique(d['ic']))}  kappa(pos Schur)={fb['kappa']:.2f}  "
              f"kappa(full4x4,norm)={fb['kfull']:.1f}  null-bearing={fb['bearing']:.1f}deg  psi*={fb['psi']:.0f}")
        print(f"       beamwidth weak/strong = {fb['ml_weak']:.2f}/{fb['ml_strong']:.2f} km  "
              f"resid-sigma={math.degrees(sig):.0f}deg  ICC={rho:.2f}  ESS_weak={essw:.1f} ESS_strong={esss:.1f}")
        print(f"       BUDGET err=ell*sig/sqrt(ESS_weak)={err_pred:.2f} km   naive(sqrt N)={err_naive*1000:.0f} m"
              f"   [empirical VERIFIED 0.74-0.91 km]")

    # 2. profiling sensitivity: full vs Schur, and weighting fragility
    print("\n" + "-" * 94)
    print("ADVERSARIAL 1 -- is 'mild kappa' an artifact of profiling psi/c or of weighting?")
    d = load("dec8")
    for wmode in ("unit", "coh", "acbal"):
        fb = fim(d, wmode)
        print(f"  dec8 weighting={wmode:6s}: kappa(pos Schur)={fb['kappa']:.2f}  kappa(full4x4)={fb['kfull']:.1f}  null-bearing={fb['bearing']:.1f}")
    # kappa of position block WITHOUT profiling psi (treat psi as known-at-gauge): compare
    w = wts(d["coh"], d["ic"], "acbal"); psi = gauge_psi(d, w)
    J = jac_fd(d, psi); F = (J * w[:, None]).T @ J
    val_noprof = np.linalg.eigvalsh(F[:2, :2])
    print(f"  dec8 position block with psi,c NOT profiled (psi fixed at gauge): kappa={val_noprof[1]/val_noprof[0]:.2f}"
          f"   (profiled Schur kappa={fim(d,'acbal')['kappa']:.2f})")

    # 3. SECTOR-RESTRICTION adversarial test: drop wide-azimuth tail (possible CPR misdecodes)
    print("\n" + "-" * 94)
    print("ADVERSARIAL 2 -- does mild kappa survive restricting to the dominant WSW sector only?")
    for rec in ("dec8", "dec14"):
        dall = load(rec); fball = fim(dall, "acbal")
        dw = load(rec, azlo=180, azhi=330)  # pure WSW
        fbw = fim(dw, "acbal")
        print(f"  {rec}: ALL az   N={dall['n']:5d} ac={len(np.unique(dall['ic'])):3d}  kappa={fball['kappa']:6.2f}  null={fball['bearing']:.0f}")
        print(f"  {rec}: WSW only N={dw['n']:5d} ac={len(np.unique(dw['ic'])):3d}  kappa={fbw['kappa']:6.2f}  null={fbw['bearing']:.0f}"
              f"   <- if this blows up, mild kappa relied on the sparse off-sector tail")
        results[f"{rec}_wsw_kappa"] = fbw["kappa"]
        results[f"{rec}_wsw_nac"] = int(len(np.unique(dw["ic"])))

    # 4. negative controls
    print("\n" + "-" * 94)
    print("CONTROLS -- phase-shuffle (expected TRIVIAL: FIM ignores phase) and aircraft-label shuffle:")
    d = load("dec8"); w = wts(d["coh"], d["ic"], "acbal"); psi = math.radians(150.0)
    J = jac_fd(d, psi); F = (J * w[:, None]).T @ J
    k0 = (lambda v: v[1] / v[0])(np.linalg.eigvalsh(F[:2, :2] - F[:2, 2:] @ np.linalg.solve(F[2:, 2:], F[2:, :2])))
    rng = np.random.default_rng(SEED); dsh = dict(d); dsh["dphi"] = d["dphi"].copy(); rng.shuffle(dsh["dphi"])
    psi_r = gauge_psi(d, w); psi_s = gauge_psi(dsh, w)
    print(f"  phase-shuffle: kappa unchanged {k0:.4f} (FIM is geometry-only -> TAUTOLOGICAL control);"
          f" gauge psi moves {math.degrees(psi_r):.0f}->{math.degrees(psi_s):.0f} deg")
    fb = fim(d, "acbal")
    g = K * np.cos(my_azel(TLA, TLO, TAL, d["lat"], d["lon"], d["alt"])[1]) * \
        np.cos(my_azel(TLA, TLO, TAL, d["lat"], d["lon"], d["alt"])[0] - math.radians(fb["psi"]))
    icc_real = icc_scalar(g, d["ic"], fb["w"])
    fake = d["ic"].copy(); rng.shuffle(fake)
    icc_fake = icc_scalar(g, fake, wts(d["coh"], fake, "acbal"))
    print(f"  aircraft-label shuffle: ICC {icc_real:.3f} -> {icc_fake:.3f}  (collapse = genuine within-track smoothness)")
    results["phaseshuf_kappa"] = float(k0); results["icc_real"] = icc_real; results["icc_shuf"] = icc_fake

    # 5. synthetic positive control
    print("\n" + "-" * 94)
    print("SYNTHETIC POSITIVE CONTROL -- multi-sector must be well-conditioned; single reproduces dec8:")
    for kind in ("multi", "single", "two"):
        sd = synth(kind)
        sfb = fim(sd, "acbal")
        essw = ess_participation(sfb["J"], sfb["w"], sd["ic"], sfb["vec"][:, 0])
        print(f"  {kind:7s}: kappa={sfb['kappa']:6.2f}  ESS_weak={essw:6.1f}/{len(np.unique(sd['ic']))}  null-bearing={sfb['bearing']:.0f}")
        results[f"synth_{kind}_kappa"] = sfb["kappa"]; results[f"synth_{kind}_essweak"] = essw

    # 6. leave-one-aircraft-out kappa stability (dec8)
    print("\n" + "-" * 94)
    print("LEAVE-ONE-AIRCRAFT-OUT kappa stability (dec8):")
    d = load("dec8"); acs = np.unique(d["ic"]); ks = []
    for a in acs:
        m = d["ic"] != a
        dd = dict(lat=d["lat"][m], lon=d["lon"][m], alt=d["alt"][m], coh=d["coh"][m], ic=d["ic"][m], dphi=d["dphi"][m], n=int(m.sum()))
        ks.append(fim(dd, "acbal")["kappa"])
    ks = np.array(ks)
    print(f"  kappa over {len(acs)} LOO fits: median {np.median(ks):.2f} range [{ks.min():.2f},{ks.max():.2f}]")
    results["loo_kappa"] = [float(np.median(ks)), float(ks.min()), float(ks.max())]

    json.dump({k: (v if not isinstance(v, np.floating) else float(v)) for k, v in results.items()},
              open(os.path.join(HERE, "obsverify_summary.json"), "w"), indent=2, default=float)
    print(f"\n[saved] {os.path.join(HERE, 'obsverify_summary.json')}")
    return results


if __name__ == "__main__":
    main()
