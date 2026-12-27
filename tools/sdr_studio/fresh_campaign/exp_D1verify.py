#!/usr/bin/env python3
"""
INDEPENDENT VERIFICATION of hyp D1 -- "the fleet as a distributed frequency reference".

Prior claim (exp_cfo.py): the ADS-B fleet blindly recovers a smooth ~1.2 ppm peak-to-peak
receiver-LO drift over the dec8 recording, cross-validated across held-out aircraft
(leave-aircraft-out CV R2=+0.072, CI[+0.014,+0.086]); vanishes under time-shuffle; not a
Doppler artifact; temporally coherent; reproduces across disjoint fleet halves (corr 0.83);
Allan dev sigma_y ~ tau. dec14 weak/inconclusive.

This script is an INDEPENDENT re-derivation. It does NOT import the prior pipeline. It:
  * builds its OWN CFO estimator (per-channel FFT peak, AVERAGED over the two channels, so
    inter-channel agreement is also measured) -- a different estimator than the prior
    combined-spectrum one;
  * recomputes CFO from raw IQ for every eligible burst (cache -> cfo_cache_D1verify_<rec>.npz);
  * reimplements the two-way fixed-effects decomposition, leave-AIRCRAFT-out CV, Doppler
    predictor, split-half, Allan dev from scratch;
  * adds ADVERSARIAL checks the prior run lacked or got wrong:
      (A) a PROPER cluster bootstrap over aircraft (resample aircraft w/ replacement, fresh
          ids) -- the prior "bootstrap over aircraft CI" only reshuffled the CV fold split of
          the SAME aircraft set, so it understated uncertainty. This is the headline audit.
      (B) a PERMUTATION null: many independent time-bin shuffles -> null distribution of CV R2
          -> an honest p-value for "CV R2 > chance".
      (C) a per-aircraft CIRCULAR-SHIFT null: rotate each aircraft's own time-ordered CFO
          series, preserving its within-track autocorrelation but destroying cross-aircraft
          time synchrony. If the "common" signal is really synchronous LO drift it must die;
          if it is an autocorrelation/ESS artifact it survives.
      (D) inter-channel CFO agreement (does the offset really look like a shared LO?).

Deterministic (SEED=20240). Reads features_rich.json + raw IQ. Repro:
    python3 fresh_campaign/exp_D1verify.py
"""
import sys, os, json, math, hashlib, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(STUDIO, "scripts"))
from adsb_beam_response import load_win, _burst_region, FS  # validated IQ primitives only

C = 299792458.0
FC = 1090e6
DATA = "../../ie497_adsb_aoa/data"
RX = {
    "dec8":  (f"{DATA}/20261208T211731.461248969_rx1.dat", f"{DATA}/20261208T211731.461248969_rx2.dat"),
    "dec14": (f"{DATA}/20261214T192114.916818175_rx1.dat", f"{DATA}/20261214T192114.916818175_rx2.dat"),
}
FEATURES = os.path.join(STUDIO, "scripts", "blindloc", "features_rich.json")
NFFT = 8192          # deliberately different from prior (16384)
SEED = 20240


# ============================================================ my CFO estimator
def my_cfo(x1, x2):
    """Independent per-burst CFO (Hz). Per channel: DC-remove, gate burst region (shared
    primitive), Hann taper, zero-padded FFT, parabolic log-peak -> f1, f2. Return the MEAN of
    the two per-channel carrier estimates (both see the same LO), the min peak prominence, and
    the inter-channel disagreement f1-f2 (a shared-LO diagnostic). None if no clean burst."""
    x1 = x1 - x1.mean(); x2 = x2 - x2.mean()
    p = np.abs(x1) ** 2 + np.abs(x2) ** 2
    reg = _burst_region(p)
    if reg is None:
        return None
    lo, hi, _ = reg
    n = hi - lo
    if n < 64:
        return None
    w = np.hanning(n)

    def peak(x):
        X = np.fft.fft(x[lo:hi] * w, NFFT)
        P = np.abs(X) ** 2
        k = int(np.argmax(P))
        a = math.log(P[(k - 1) % NFFT] + 1e-30); b = math.log(P[k] + 1e-30); c = math.log(P[(k + 1) % NFFT] + 1e-30)
        den = a - 2 * b + c
        d = 0.5 * (a - c) / den if abs(den) > 1e-12 else 0.0
        kf = k + d
        if kf > NFFT / 2:
            kf -= NFFT
        return kf * FS / NFFT, float(P[k] / (np.median(P) + 1e-30))

    f1, pr1 = peak(x1); f2, pr2 = peak(x2)
    return 0.5 * (f1 + f2), min(pr1, pr2), f1 - f2


# ============================================================ synthetic ADS-B burst (controls)
def synth_adsb(cfo_hz, snr_db, phi0=0.0, seed=0, interch_phase=0.5):
    rng = np.random.default_rng(seed)
    win = 1400; pad = 700; nbit = 112
    env = np.zeros(win)

    def pulse(t0_us):
        aa = int(round(t0_us * 2.4)); bb = int(round((t0_us + 0.5) * 2.4))
        env[pad + aa:pad + bb] = 1.0
    for t0 in (0, 1.0, 3.5, 4.5):
        pulse(t0)
    for i, bt in enumerate(rng.integers(0, 2, nbit)):
        pulse(8.0 + i * 1.0 + (0.0 if bt else 0.5))
    t = np.arange(win)
    carrier = np.exp(1j * (2 * math.pi * cfo_hz * t / FS + phi0))
    sig = env * carrier * math.sqrt(10 ** (snr_db / 10))
    n1 = (rng.standard_normal(win) + 1j * rng.standard_normal(win)) / math.sqrt(2)
    n2 = (rng.standard_normal(win) + 1j * rng.standard_normal(win)) / math.sqrt(2)
    return (sig + n1).astype(np.complex64), (sig * np.exp(1j * interch_phase) + n2).astype(np.complex64)


def validate_estimator():
    rows = []
    for snr in [8, 10, 12, 15, 20]:
        errs = []
        for s in range(300):
            true = np.random.default_rng(30000 + s).uniform(-1.2e5, 1.2e5)
            x1, x2 = synth_adsb(true, snr, seed=30000 + s)
            est = my_cfo(x1, x2)
            if est is not None:
                errs.append(est[0] - true)
        errs = np.array(errs)
        rows.append(dict(snr_db=snr, n=len(errs), bias_hz=float(errs.mean()),
                         std_hz=float(errs.std()), rms_hz=float(np.sqrt((errs ** 2).mean()))))
    return rows


# ============================================================ CFO extraction (cached)
def load_rows(rec):
    return [r for r in json.load(open(FEATURES)) if r["rec"] == rec]


def extract_cfo(rec, rows):
    cache = os.path.join(HERE, f"cfo_cache_D1verify_{rec}.npz")
    rx1, rx2 = RX[rec]
    key = hashlib.md5((f"{rec}:{len(rows)}:{os.path.getmtime(rx1):.0f}:{NFFT}:v2").encode()).hexdigest()
    if os.path.exists(cache):
        z = np.load(cache, allow_pickle=True)
        if str(z["key"]) == key:
            return {k: z[k] for k in ("t", "ic", "cfo", "prom", "dch", "snr", "coh", "rng", "el", "az")}
    print(f"[extract] {rec}: measuring CFO from IQ for {len(rows)} bursts ...", flush=True)
    t0 = time.time()
    t = []; ic = []; cfo = []; prom = []; dch = []; snr = []; coh = []; rng = []; el = []; az = []
    for j, r in enumerate(rows):
        s0 = int(r["t"] * FS) - 700
        x1 = load_win(rx1, s0, 1400); x2 = load_win(rx2, s0, 1400)
        if len(x1) < 1400 or len(x2) < 1400:
            continue
        e = my_cfo(x1, x2)
        if e is None:
            continue
        t.append(r["t"]); ic.append(r["ic"]); cfo.append(e[0]); prom.append(e[1]); dch.append(e[2])
        snr.append(max(r["snr1_db"], r["snr2_db"])); coh.append(r["coh"])
        rng.append(r["rng_km"]); el.append(r["el"]); az.append(r["az"])
        if (j + 1) % 5000 == 0:
            print(f"    {j+1}/{len(rows)}  ({time.time()-t0:.0f}s)", flush=True)
    d = dict(t=np.array(t), ic=np.array(ic), cfo=np.array(cfo), prom=np.array(prom), dch=np.array(dch),
             snr=np.array(snr), coh=np.array(coh), rng=np.array(rng), el=np.array(el), az=np.array(az))
    np.savez(cache, key=key, **d)
    print(f"[extract] {rec}: {len(t)} CFOs in {time.time()-t0:.0f}s", flush=True)
    return d


# ============================================================ Doppler predictor (range-rate)
def doppler_predictor(t, ic, rng_km):
    D = np.zeros(len(t))
    for a in np.unique(ic):
        m = np.where(ic == a)[0]
        if m.size < 5:
            continue
        tt = t[m]; rr = rng_km[m] * 1000.0
        o = np.argsort(tt); tt = tt[o]; rr = rr[o]; m = m[o]
        med = np.median(rr); mad = np.median(np.abs(rr - med)) + 1e-6
        good = np.abs(rr - med) < 6 * mad
        if good.sum() < 5:
            continue
        t0 = tt[good].mean()
        try:
            cf = np.polyfit(tt[good] - t0, rr[good], 2)
        except Exception:
            continue
        rdot = np.polyval(np.polyder(cf), tt - t0)
        D[m] = np.clip(-rdot / C * FC, -1500, 1500)
    return D


# ============================================================ FE decomposition
def build_bins(t, bin_s):
    t0 = t.min()
    b = np.floor((t - t0) / bin_s).astype(int)
    uniq = np.unique(b)
    remap = {v: i for i, v in enumerate(uniq)}
    bi = np.array([remap[v] for v in b])
    centers = np.array([t0 + (v + 0.5) * bin_s for v in uniq])
    return bi, centers


def fit_twoway(y, bi, aci, D, w, nbin, nac, fit_dopp=True):
    """Weighted LS: intercept + (nbin-1) bin dummies + (nac-1) ac dummies + beta*D.
    L[bin] measured relative to bin 0."""
    N = len(y)
    cols = [np.ones(N)]
    for bb in range(1, nbin):
        cols.append((bi == bb).astype(float))
    for aa in range(1, nac):
        cols.append((aci == aa).astype(float))
    if fit_dopp:
        cols.append(D)
    X = np.array(cols).T
    sw = np.sqrt(w)
    coef, *_ = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)
    L = np.zeros(nbin)
    L[1:] = coef[1:nbin]
    beta = coef[-1] if fit_dopp else 0.0
    resid = y - X @ coef
    return L, float(beta), resid


def leave_ac_out_cv(y, ic, aci, D, w, bi, nbin, rng_seed, kfold=5, fit_dopp=True, fold_key=None):
    """K-fold leave-AIRCRAFT-out. L(t) learned on train aircraft predicts the Doppler-removed,
    per-aircraft-demeaned CFO fluctuations of ENTIRELY held-out aircraft (regression through
    origin, inverse-var weighted). Returns pooled slope + R2 (weighted variance reduction).

    fold_key (optional): array used ONLY for fold assignment. Defaults to aci. In the cluster
    bootstrap this is the ORIGINAL aircraft id, so duplicated copies of one real aircraft never
    split across train/test (leakage-free), while aci stays the fresh per-copy id used for the
    fixed effects and per-aircraft demeaning."""
    rs = np.random.default_rng(rng_seed)
    if fold_key is None:
        fold_key = aci
    acs = np.unique(fold_key)
    rs.shuffle(acs)
    folds = np.array_split(acs, kfold)
    Lhat_all = np.zeros(nbin); nfit = 0
    all_f = []; all_Lx = []; all_w = []
    for f in range(kfold):
        test = set(folds[f].tolist())
        tr = np.array([a not in test for a in fold_key]); te = ~tr
        if tr.sum() < 100 or te.sum() < 30:
            continue
        tr_ac = np.unique(aci[tr]); amap = {a: i for i, a in enumerate(tr_ac)}
        aci_tr = np.array([amap[a] for a in aci[tr]])
        L, beta, _ = fit_twoway(y[tr], bi[tr], aci_tr, D[tr], w[tr], nbin, len(tr_ac), fit_dopp)
        Lhat_all += L; nfit += 1
        for a in np.unique(aci[te]):
            mm = np.where(aci == a)[0]
            r = y[mm] - beta * D[mm]
            ww = w[mm]
            mu = np.sum(ww * r) / np.sum(ww)
            fb = r - mu
            Lx = L[bi[mm]]
            Lx = Lx - np.sum(ww * Lx) / np.sum(ww)
            all_f.append(fb); all_Lx.append(Lx); all_w.append(ww)
    if not all_f:
        return dict(slope=float("nan"), r2=float("nan"), nfit=0, Lhat=Lhat_all.tolist())
    F = np.concatenate(all_f); LX = np.concatenate(all_Lx); W = np.concatenate(all_w)
    sse0 = np.sum(W * F ** 2)
    denom = np.sum(W * LX ** 2)
    if denom < 1e-12:
        return dict(slope=0.0, r2=0.0, nfit=nfit, Lhat=(Lhat_all / max(nfit, 1)).tolist())
    slope = np.sum(W * LX * F) / denom
    r2 = 1 - np.sum(W * (F - slope * LX) ** 2) / sse0
    return dict(slope=float(slope), r2=float(r2), nfit=nfit, n=int(len(F)),
                Lhat=(Lhat_all / max(nfit, 1)).tolist())


def splithalf_corr(cfo, bi, aci, D, w, nbin, nac, nseed=60, base_seed=0):
    corrs = []
    for s in range(nseed):
        rs = np.random.default_rng(base_seed + s)
        acs = np.arange(nac); rs.shuffle(acs)
        hA = set(acs[:nac // 2].tolist())
        mA = np.array([a in hA for a in aci]); mB = ~mA

        def fitL(m):
            ac = np.unique(aci[m]); amap = {a: i for i, a in enumerate(ac)}
            acl = np.array([amap[a] for a in aci[m]])
            L, _, _ = fit_twoway(cfo[m], bi[m], acl, D[m], w[m], nbin, len(ac), True)
            cov = np.array([(bi[m] == b).sum() for b in range(nbin)])
            return np.where(cov >= 3, L, np.nan)
        LA = fitL(mA); LB = fitL(mB)
        ok = np.isfinite(LA) & np.isfinite(LB)
        if ok.sum() < 4:
            continue
        a = LA[ok] - np.nanmean(LA[ok]); b = LB[ok] - np.nanmean(LB[ok])
        if np.std(a) < 1e-9 or np.std(b) < 1e-9:
            continue
        corrs.append(float(np.corrcoef(a, b)[0, 1]))
    corrs = np.array(corrs)
    return dict(median=float(np.median(corrs)), q25=float(np.percentile(corrs, 25)),
                q75=float(np.percentile(corrs, 75)), frac_pos=float(np.mean(corrs > 0)), n=len(corrs))


def allan_dev(L, tau0):
    y = np.array(L) / FC; N = len(y); out = []
    for mfac in [1, 2, 3, 4, 6, 8]:
        if N < 2 * mfac + 1:
            break
        ybar = np.array([y[i:i + mfac].mean() for i in range(0, N - mfac + 1)])
        diffs = ybar[mfac:] - ybar[:-mfac]
        if len(diffs) < 1:
            continue
        out.append((float(mfac * tau0), float(math.sqrt(0.5 * np.mean(diffs ** 2)))))
    return out


def lag1(x):
    x = np.array(x, float); x = x - x.mean()
    return float(np.sum(x[1:] * x[:-1]) / (np.sum(x * x) + 1e-30))


# ============================================================ data prep
def prepare(rec, d, coh_min=0.8, snr_min=10.0, prom_min=50.0, trim_hz=3000.0, min_ac=8):
    t, ic, cfo = d["t"], d["ic"], d["cfo"]
    snr, coh, prom, rng = d["snr"], d["coh"], d["prom"], d["rng"]
    keep = (coh >= coh_min) & (snr >= snr_min) & (prom >= prom_min) & (rng > 2) & (rng < 200) & (np.abs(cfo) < 4e5)
    t, ic, cfo, snr, rng = t[keep], ic[keep], cfo[keep], snr[keep], rng[keep]
    n_pre = len(cfo)
    trim = np.ones(len(cfo), bool)
    for a in np.unique(ic):
        m = np.where(ic == a)[0]
        trim[m[np.abs(cfo[m] - np.median(cfo[m])) > trim_hz]] = False
    n_trim = int((~trim).sum())
    t, ic, cfo, snr, rng = (v[trim] for v in (t, ic, cfo, snr, rng))
    uic, cnt = np.unique(ic, return_counts=True)
    good = set(uic[cnt >= min_ac].tolist())
    gm = np.array([a in good for a in ic])
    t, ic, cfo, snr, rng = (v[gm] for v in (t, ic, cfo, snr, rng))
    o = np.argsort(t)
    t, ic, cfo, snr, rng = (v[o] for v in (t, ic, cfo, snr, rng))
    acs = np.unique(ic); amap = {a: i for i, a in enumerate(acs)}
    aci = np.array([amap[a] for a in ic])
    D = doppler_predictor(t, ic, rng)
    w = np.clip(10 ** (snr / 10.0), 1, 1e3)
    return dict(t=t, ic=ic, cfo=cfo, snr=snr, rng=rng, aci=aci, D=D, w=w,
                nac=len(acs), n_pre=n_pre, n_trim=n_trim)


# ============================================================ main per-session analysis
def analyse(rec, d, bin_s=30.0, n_boot=400, n_perm=300):
    P = prepare(rec, d)
    t, cfo, aci, D, w, nac = P["t"], P["cfo"], P["aci"], P["D"], P["w"], P["nac"]
    bi, centers = build_bins(t, bin_s)
    nbin = len(centers)

    # in-sample two-way FE + within-aircraft residual scatter
    L, beta, resid = fit_twoway(cfo, bi, aci, D, w, nbin, nac, True)
    within_std = float(np.std(resid))

    # headline: leave-aircraft-out CV (point estimate)
    cv = leave_ac_out_cv(cfo, P["ic"], aci, D, w, bi, nbin, SEED, kfold=5, fit_dopp=True)
    Lcv = np.array(cv["Lhat"])
    drift_pp = float(np.ptp(Lcv)); drift_std = float(np.std(Lcv))

    # --- (A) PROPER cluster bootstrap over aircraft (resample aircraft w/ replacement, fresh ids).
    #     Two variants: 'leaky' lets duplicate copies of one real aircraft split across CV folds
    #     (anti-conservative, inflates R2); 'clean' keeps all copies of a resampled aircraft in the
    #     same fold via fold_key=original-id (leakage-free). Honest CI is bracketed by the two.
    boot = []; bootc = []
    rs = np.random.default_rng(SEED + 7)
    uac = np.unique(aci)
    idx_by_ac = {a: np.where(aci == a)[0] for a in uac}
    for b in range(n_boot):
        pick = rs.choice(uac, size=len(uac), replace=True)
        rows = []; newaci = []; origid = []
        for newid, a in enumerate(pick):
            ii = idx_by_ac[a]
            rows.append(ii); newaci.append(np.full(len(ii), newid)); origid.append(np.full(len(ii), int(a)))
        rows = np.concatenate(rows); newaci = np.concatenate(newaci); origid = np.concatenate(origid)
        cvb = leave_ac_out_cv(cfo[rows], None, newaci, D[rows], w[rows], bi[rows], nbin,
                              SEED + 1000 + b, kfold=5, fit_dopp=True)
        cvc = leave_ac_out_cv(cfo[rows], None, newaci, D[rows], w[rows], bi[rows], nbin,
                              SEED + 1000 + b, kfold=5, fit_dopp=True, fold_key=origid)
        if np.isfinite(cvb["r2"]):
            boot.append(cvb["r2"])
        if np.isfinite(cvc["r2"]):
            bootc.append(cvc["r2"])
    boot = np.array(boot); bootc = np.array(bootc)
    boot_ci = (float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5)))
    boot_frac_pos = float(np.mean(boot > 0))
    bootc_ci = (float(np.percentile(bootc, 2.5)), float(np.percentile(bootc, 97.5)))
    bootc_frac_pos = float(np.mean(bootc > 0))

    # --- (B) PERMUTATION null: independent time-bin shuffles -> null dist of CV R2
    perm = []
    rsp = np.random.default_rng(SEED + 3)
    for p in range(n_perm):
        bsh = bi.copy(); rsp.shuffle(bsh)
        cvp = leave_ac_out_cv(cfo, P["ic"], aci, D, w, bsh, nbin, SEED + 2000 + p, kfold=5, fit_dopp=True)
        if np.isfinite(cvp["r2"]):
            perm.append(cvp["r2"])
    perm = np.array(perm)
    perm_p = float((np.sum(perm >= cv["r2"]) + 1) / (len(perm) + 1))

    # --- (C) per-aircraft CIRCULAR-SHIFT null: preserve within-track autocorr, break synchrony
    circ = []
    rsc = np.random.default_rng(SEED + 5)
    for cc in range(n_perm):
        cfo_sh = cfo.copy()
        for a in uac:
            ii = idx_by_ac[a]            # already time-sorted globally
            sft = int(rsc.integers(1, len(ii))) if len(ii) > 1 else 0
            cfo_sh[ii] = cfo[ii][(np.arange(len(ii)) + sft) % len(ii)]
        cvc = leave_ac_out_cv(cfo_sh, P["ic"], aci, D, w, bi, nbin, SEED + 3000 + cc, kfold=5, fit_dopp=True)
        if np.isfinite(cvc["r2"]):
            circ.append(cvc["r2"])
    circ = np.array(circ)
    circ_p = float((np.sum(circ >= cv["r2"]) + 1) / (len(circ) + 1))

    # Doppler diagnostics
    _, beta_only, _ = fit_twoway(cfo, bi, aci, D, w, nbin, nac, True)
    Dsh = D.copy(); np.random.default_rng(SEED + 9).shuffle(Dsh)
    _, beta_shuf, _ = fit_twoway(cfo, bi, aci, Dsh, w, nbin, nac, True)
    cv_noD = leave_ac_out_cv(cfo, P["ic"], aci, D * 0, w, bi, nbin, SEED, kfold=5, fit_dopp=False)
    LnoD = np.array(cv_noD["Lhat"])
    corr_withD_noD = float(np.corrcoef(Lcv - Lcv.mean(), LnoD - LnoD.mean())[0, 1])
    md = np.array([D[bi == b].mean() if (bi == b).any() else 0.0 for b in range(nbin)])
    A = np.vstack([md - md.mean(), np.ones(nbin)]).T
    sol, *_ = np.linalg.lstsq(A, Lcv - Lcv.mean(), rcond=None)
    r2_fleetDopp = float(1 - np.sum((Lcv - Lcv.mean() - A @ sol) ** 2) / (np.sum((Lcv - Lcv.mean()) ** 2) + 1e-30))
    fleet_dopp_pp = float(np.ptp(md))

    autocorr = lag1(Lcv)
    sh = splithalf_corr(cfo, bi, aci, D, w, nbin, nac, nseed=60, base_seed=SEED + 50)
    allan = allan_dev(Lcv, centers[1] - centers[0] if nbin > 1 else bin_s)

    return dict(
        rec=rec, n_bursts=int(len(cfo)), n_ac=int(nac), nbin=int(nbin), bin_s=bin_s,
        span_s=float(t.max() - t.min()), n_pre_trim=int(P["n_pre"]), n_trimmed=int(P["n_trim"]),
        trim_frac=float(P["n_trim"] / max(P["n_pre"], 1)),
        cfo_median=float(np.median(cfo)), cfo_iqr=float(np.percentile(cfo, 75) - np.percentile(cfo, 25)),
        within_resid_std_hz=within_std,
        cv_r2=cv["r2"], cv_slope=cv["slope"], cv_n=cv.get("n"),
        boot_ci=boot_ci, boot_median=float(np.median(boot)), boot_frac_pos=boot_frac_pos, n_boot=len(boot),
        bootc_ci=bootc_ci, bootc_median=float(np.median(bootc)), bootc_frac_pos=bootc_frac_pos,
        boot_dist=boot.tolist(), bootc_dist=bootc.tolist(),
        perm_mean=float(perm.mean()), perm_p95=float(np.percentile(perm, 95)), perm_max=float(perm.max()),
        perm_p=perm_p, n_perm=len(perm),
        circ_mean=float(circ.mean()), circ_p95=float(np.percentile(circ, 95)), circ_max=float(circ.max()),
        circ_p=circ_p, n_circ=len(circ),
        beta=beta, beta_shuf=beta_shuf, cv_r2_noDopp=cv_noD["r2"], corr_L_withD_noD=corr_withD_noD,
        r2_L_vs_fleetDopp=r2_fleetDopp, fleet_dopp_pp_hz=fleet_dopp_pp,
        drift_pp_hz=drift_pp, drift_std_hz=drift_std, drift_ppm_pp=drift_pp / 1090.0,
        L_autocorr_lag1=autocorr, splithalf=sh, allan=allan,
        centers=centers.tolist(), L_cv=Lcv.tolist(), fleet_dopp=md.tolist(),
        boot=boot.tolist(), perm=perm.tolist(), circ=circ.tolist(), t0=float(t.min()),
    )


# ============================================================ synthetic fleet control (own impl)
def synth_fleet(schedule, bin_s=30.0, drift_amp=300.0, noise_hz=120.0, inject=True, seed=777):
    rs = np.random.default_rng(seed)
    t = schedule["t"]; aci = schedule["aci"]; nac = int(aci.max() + 1)
    t0 = t.min(); span = t.max() - t.min()

    def Ltrue(tt):
        x = (tt - t0) / span
        return drift_amp * (0.6 * x + 0.4 * np.sin(2 * math.pi * 1.5 * x))
    Tx = rs.uniform(-3e4, 3e4, nac)
    dop_rate = rs.uniform(-6, -1, nac)
    D = np.zeros(len(t)); y = np.zeros(len(t))
    for a in range(nac):
        m = np.where(aci == a)[0]; tt = t[m]
        Dt = dop_rate[a] * (tt - tt.mean()); D[m] = Dt
        y[m] = (Ltrue(tt) if inject else 0.0) + Tx[a] + Dt
    y = y + rs.normal(0, noise_hz, len(y))
    w = np.ones(len(y)); bi, centers = build_bins(t, bin_s)
    cv = leave_ac_out_cv(y, None, aci, D, w, bi, len(centers), seed, kfold=5)
    Lcv = np.array(cv["Lhat"]); Lt = Ltrue(centers)
    a1 = Lcv - Lcv.mean(); a2 = Lt - Lt.mean()
    corr = float(np.corrcoef(a1, a2)[0, 1]) if inject else float("nan")
    rmse = float(np.sqrt(np.mean((a1 - a2) ** 2))) if inject else float("nan")
    return dict(corr=corr, rmse_hz=rmse, cv_r2=cv["r2"], cv_slope=cv["slope"], drift_pp=float(np.ptp(Lcv)))


if __name__ == "__main__":
    np.random.seed(SEED)
    out = {}
    print("=" * 72)
    print("STAGE 1  independent estimator validation (synthetic single-burst)")
    out["estimator"] = validate_estimator()
    for r in out["estimator"]:
        print("  SNR=%2d  bias=%+7.1f  std=%7.1f  rms=%7.1f Hz  (n=%d)"
              % (r["snr_db"], r["bias_hz"], r["std_hz"], r["rms_hz"], r["n"]))

    data = {rec: extract_cfo(rec, load_rows(rec)) for rec in ("dec8", "dec14")}

    # (D) inter-channel CFO agreement on the clean set
    print("=" * 72)
    print("STAGE 2  inter-channel CFO agreement (shared-LO diagnostic)")
    out["interchannel"] = {}
    for rec in ("dec8", "dec14"):
        dd = data[rec]
        keep = (dd["coh"] >= 0.8) & (dd["snr"] >= 10) & (dd["prom"] >= 50) & (np.abs(dd["cfo"]) < 4e5)
        dch = dd["dch"][keep]
        # robust: among bursts where the two channels broadly agree (both found the carrier)
        good = np.abs(dch) < 3000
        out["interchannel"][rec] = dict(median_hz=float(np.median(dch)), frac_within_500hz=float(np.mean(np.abs(dch) < 500)),
                                        median_abs_good_hz=float(np.median(np.abs(dch[good]))), n=int(keep.sum()))
        print(f"  {rec}: median(f1-f2)={np.median(dch):+.1f} Hz, {100*np.mean(np.abs(dch)<500):.0f}% within 500 Hz; "
              f"median|f1-f2| among agreeing={np.median(np.abs(dch[good])):.0f} Hz")

    print("=" * 72)
    print("STAGE 3  two-way FE + leave-AIRCRAFT-out CV + PROPER aircraft bootstrap + null dists")
    out["sessions"] = {}
    for rec in ("dec8", "dec14"):
        a = analyse(rec, data[rec])
        out["sessions"][rec] = a
        print(f"\n-- {rec}: {a['n_bursts']} bursts, {a['n_ac']} ac, span {a['span_s']:.0f}s, {a['nbin']}x{a['bin_s']:.0f}s bins "
              f"(trim {a['n_trimmed']}/{a['n_pre_trim']}={100*a['trim_frac']:.1f}%)")
        print(f"   within-aircraft resid std {a['within_resid_std_hz']:.0f} Hz; CFO median {a['cfo_median']:.0f} IQR {a['cfo_iqr']:.0f}")
        print(f"   Doppler beta={a['beta']:+.3f} (shuffled {a['beta_shuf']:+.3f})")
        print(f"   HEADLINE leave-ac-out CV R2 = {a['cv_r2']:+.4f}  slope={a['cv_slope']:+.3f}  (n={a['cv_n']})")
        print(f"   [A] aircraft bootstrap (leaky)  : median {a['boot_median']:+.4f}  95%CI[{a['boot_ci'][0]:+.4f},{a['boot_ci'][1]:+.4f}]  frac>0={a['boot_frac_pos']:.3f}  (B={a['n_boot']})")
        print(f"   [A] aircraft bootstrap (leakfree): median {a['bootc_median']:+.4f}  95%CI[{a['bootc_ci'][0]:+.4f},{a['bootc_ci'][1]:+.4f}]  frac>0={a['bootc_frac_pos']:.3f}")
        print(f"   [B] time-shuffle PERM null: mean {a['perm_mean']:+.5f}  p95 {a['perm_p95']:+.5f}  max {a['perm_max']:+.5f}  -> p={a['perm_p']:.4f}")
        print(f"   [C] circ-shift null (keeps within-track autocorr): mean {a['circ_mean']:+.5f}  p95 {a['circ_p95']:+.5f}  max {a['circ_max']:+.5f}  -> p={a['circ_p']:.4f}")
        print(f"   recovered drift pp {a['drift_pp_hz']:.0f} Hz = {a['drift_ppm_pp']:.3f} ppm; corr(L_withD,L_noD)={a['corr_L_withD_noD']:+.3f}")
        print(f"   L vs fleet-Doppler R2={a['r2_L_vs_fleetDopp']:.3f} (fleet-Dopp pp {a['fleet_dopp_pp_hz']:.0f} Hz); L lag-1 autocorr {a['L_autocorr_lag1']:+.3f}")
        print(f"   split-half fleet corr median {a['splithalf']['median']:+.3f} IQR[{a['splithalf']['q25']:+.3f},{a['splithalf']['q75']:+.3f}] frac>0={a['splithalf']['frac_pos']:.2f}")
        print(f"   Allan sigma_y(tau): " + ", ".join(f"{tt:.0f}s={v*1e9:.0f}ppb" for tt, v in a['allan']))

    print("=" * 72)
    print("STAGE 4  synthetic fleet positive control + twin null (dec8 schedule)")
    P8 = prepare("dec8", data["dec8"])
    sched = dict(t=P8["t"], aci=P8["aci"])
    pc = synth_fleet(sched, inject=True); nc = synth_fleet(sched, inject=False, seed=888)
    out["synth_pos"] = pc; out["synth_null"] = nc
    print(f"   positive: corr(L_hat,L_true)={pc['corr']:.3f} RMSE={pc['rmse_hz']:.0f} Hz CV R2={pc['cv_r2']:.3f} slope={pc['cv_slope']:+.3f}")
    print(f"   twin null: CV R2={nc['cv_r2']:+.5f} drift_pp={nc['drift_pp']:.0f} Hz (should be ~0)")

    print("=" * 72)
    print("STAGE 5  bin-width sensitivity (dec8)")
    out["sensitivity"] = []
    for bs in (20.0, 30.0, 60.0, 120.0):
        a = analyse("dec8", data["dec8"], bin_s=bs, n_boot=150, n_perm=120)
        out["sensitivity"].append(dict(bin_s=bs, cv_r2=a["cv_r2"], boot_ci=a["boot_ci"],
                                       boot_frac_pos=a["boot_frac_pos"], drift_pp=a["drift_pp_hz"], perm_p=a["perm_p"]))
        print(f"   bin={bs:5.0f}s  CV R2={a['cv_r2']:+.4f}  bootCI[{a['boot_ci'][0]:+.4f},{a['boot_ci'][1]:+.4f}] frac>0={a['boot_frac_pos']:.2f}  perm_p={a['perm_p']:.3f}  drift_pp={a['drift_pp_hz']:.0f}")

    json.dump(out, open(os.path.join(HERE, "D1verify_results.json"), "w"), indent=2)
    print("\nwrote D1verify_results.json")
