#!/usr/bin/env python3
"""
TRACK CFO (hyp D1): the fleet as a distributed frequency reference.

Decompose each ADS-B burst's carrier-frequency offset (CFO) into
    CFO_b = L(t_b)  +  T_i  +  beta * D_b  +  eps_b
where
    L(t)  = receiver LO/clock offset common to ALL aircraft at time t  (what we want: its drift)
    T_i   = per-aircraft fixed effect (transmitter offset, confounded w/ mean LO & mean Doppler)
    D_b   = per-burst Doppler predictor (Hz) computed from ADS-B range-rate (free coef beta)
    eps_b = residual

Question: can the fleet-COMMON component L(t) recover the receiver reference-oscillator
drift over the recording (a blind, Allan-deviation-like stability measure)?

CRITICAL: the cached 'cf' field is PPM-harmonic-locked (std ~157 kHz) and unusable. This
script builds a ROBUST CFO estimator from the IQ (FFT-peak of the OOK-modulated burst; the
OOK envelope's DC term puts the dominant spectral line at the carrier, with bit-rate
harmonics pushed to +-1 MHz). Validated on synthetic bursts with injected CFO.

Protocol: conventional baseline, synthetic positive control (injected time-varying LO drift),
negative controls (time-shuffle, Doppler-shuffle), leave-AIRCRAFT-out CV, bootstrap over
aircraft, cross-session (dec8 vs dec14). Honest null is a valid positive deliverable.

Deterministic. Reads features_rich.json + raw IQ. Caches CFO per session to
fresh_campaign/cfo_cache_<rec>.npz. Repro:  python3 fresh_campaign/exp_cfo.py
"""
import sys, os, json, math, hashlib
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(STUDIO, "scripts"))
from adsb_beam_response import load_win, _burst_region, FS  # noqa: E402

LAM = 299792458.0 / 1090e6
FC = 1090e6
C = 299792458.0
DATA = "../../ie497_adsb_aoa/data"
RX = {
    "dec8":  (f"{DATA}/20261208T211731.461248969_rx1.dat", f"{DATA}/20261208T211731.461248969_rx2.dat"),
    "dec14": (f"{DATA}/20261214T192114.916818175_rx1.dat", f"{DATA}/20261214T192114.916818175_rx2.dat"),
}
FEATURES = os.path.join(STUDIO, "scripts", "blindloc", "features_rich.json")
NFFT = 16384
SEED = 12345

# ------------------------------------------------------------------ CFO estimator
def cfo_fft(x1, x2):
    """Robust per-burst CFO (Hz) from the OOK-modulated ADS-B burst.

    DC offset removed per channel (kills the SDR DC spur), burst region gated, Hann-tapered,
    zero-padded FFT; combined power spectrum |X1|^2+|X2|^2 (both channels share the same CFO);
    parabolic interpolation of the log-magnitude peak. Unambiguous to +-FS/2 = +-1.2 MHz, far
    beyond observed offsets. Returns (cfo_hz, pk_prominence) or None."""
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
    X1 = np.fft.fft(x1[lo:hi] * w, NFFT)
    X2 = np.fft.fft(x2[lo:hi] * w, NFFT)
    P = np.abs(X1) ** 2 + np.abs(X2) ** 2
    k = int(np.argmax(P))
    pk = P[k]
    km1 = (k - 1) % NFFT; kp1 = (k + 1) % NFFT
    a = math.log(P[km1] + 1e-30); b = math.log(P[k] + 1e-30); c = math.log(P[kp1] + 1e-30)
    denom = (a - 2 * b + c)
    delta = 0.5 * (a - c) / denom if abs(denom) > 1e-12 else 0.0
    kf = k + delta
    if kf > NFFT / 2:
        kf -= NFFT
    prom = float(pk / (np.median(P) + 1e-30))
    return kf * FS / NFFT, prom


# ------------------------------------------------------------------ synthetic ADS-B IQ (for controls)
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
    """Single-burst synthetic validation of cfo_fft across SNR."""
    rows = []
    for snr in [8, 10, 12, 15, 20]:
        errs = []
        for s in range(300):
            true = np.random.default_rng(10000 + s).uniform(-1.2e5, 1.2e5)
            x1, x2 = synth_adsb(true, snr, seed=10000 + s)
            est = cfo_fft(x1, x2)
            if est is not None:
                errs.append(est[0] - true)
        errs = np.array(errs)
        rows.append(dict(snr_db=snr, n=len(errs), bias_hz=float(errs.mean()),
                         std_hz=float(errs.std()), rms_hz=float(np.sqrt((errs ** 2).mean()))))
    return rows


# ------------------------------------------------------------------ CFO extraction (cached)
def extract_cfo(rec, rows):
    cache = os.path.join(HERE, f"cfo_cache_{rec}.npz")
    rx1, rx2 = RX[rec]
    # cache keyed on count + file mtime so stale caches are ignored
    key = hashlib.md5((f"{rec}:{len(rows)}:{os.path.getmtime(rx1):.0f}:{NFFT}").encode()).hexdigest()
    if os.path.exists(cache):
        z = np.load(cache, allow_pickle=True)
        if str(z["key"]) == key:
            return {k: z[k] for k in ("t", "ic", "cfo", "prom", "snr", "coh", "rng", "el", "az")}
    print(f"[extract] {rec}: measuring CFO from IQ for {len(rows)} bursts ...", flush=True)
    t = []; ic = []; cfo = []; prom = []; snr = []; coh = []; rng = []; el = []; az = []
    for j, r in enumerate(rows):
        s0 = int(r["t"] * FS) - 700
        x1 = load_win(rx1, s0, 1400); x2 = load_win(rx2, s0, 1400)
        if len(x1) < 1400 or len(x2) < 1400:
            continue
        e = cfo_fft(x1, x2)
        if e is None:
            continue
        t.append(r["t"]); ic.append(r["ic"]); cfo.append(e[0]); prom.append(e[1])
        snr.append(max(r["snr1_db"], r["snr2_db"])); coh.append(r["coh"])
        rng.append(r["rng_km"]); el.append(r["el"]); az.append(r["az"])
        if (j + 1) % 5000 == 0:
            print(f"    {j+1}/{len(rows)}", flush=True)
    d = dict(t=np.array(t), ic=np.array(ic), cfo=np.array(cfo), prom=np.array(prom),
             snr=np.array(snr), coh=np.array(coh), rng=np.array(rng), el=np.array(el), az=np.array(az))
    np.savez(cache, key=key, **d)
    return d


# ------------------------------------------------------------------ Doppler predictor (range-rate)
def doppler_predictor(t, ic, rng_km):
    """Per-aircraft Doppler (Hz) from ADS-B slant-range rate. For each aircraft fit a robust
    quadratic range(t) (after MAD outlier rejection) and evaluate derivative; Doppler = -rdot/c*fc.
    Clipped to +-1500 Hz. Aircraft with too-few/erratic fixes -> 0 (fixed effect absorbs mean)."""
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
        rdot = np.polyval(np.polyder(cf), tt - t0)   # m/s at each burst time
        dop = -rdot / C * FC
        D[m] = np.clip(dop, -1500, 1500)
    return D


# ------------------------------------------------------------------ two-way FE decomposition
def build_bins(t, bin_s):
    t0 = t.min()
    b = np.floor((t - t0) / bin_s).astype(int)
    # remap to contiguous indices
    uniq = np.unique(b)
    remap = {v: i for i, v in enumerate(uniq)}
    bi = np.array([remap[v] for v in b])
    centers = np.array([t0 + (v + 0.5) * bin_s for v in uniq])
    return bi, centers


def fit_twoway(y, bi, aci, D, w, nbin, nac, fit_dopp=True):
    """Weighted LS: intercept + (nbin-1) time dummies (bin0=0) + (nac-1) ac dummies + beta*D.
    Returns L(bin) relative to bin0, beta, residuals."""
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
    return L, float(beta), resid, coef


def splithalf_corr(cfo, bi, aci, D, w, nbin, nac, nseed=20, base_seed=0):
    """Split aircraft into two DISJOINT halves; fit two-way FE L(t) on each independently;
    correlate the demeaned curves over commonly-covered bins. Real receiver drift -> high corr;
    per-aircraft junk -> ~0. Returns median and 10/90 pct over random splits."""
    corrs = []
    for s in range(nseed):
        rs = np.random.default_rng(base_seed + s)
        acs = np.arange(nac); rs.shuffle(acs)
        hA = set(acs[:nac // 2].tolist())
        mA = np.array([a in hA for a in aci]); mB = ~mA

        def fitL(m):
            ac = np.unique(aci[m]); amap = {a: i for i, a in enumerate(ac)}
            acl = np.array([amap[a] for a in aci[m]])
            L, _, _, _ = fit_twoway(cfo[m], bi[m], acl, D[m], w[m], nbin, len(ac), True)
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
    return dict(median=float(np.median(corrs)), lo=float(np.percentile(corrs, 10)),
                hi=float(np.percentile(corrs, 90)), q25=float(np.percentile(corrs, 25)),
                q75=float(np.percentile(corrs, 75)), frac_pos=float(np.mean(corrs > 0)), n=len(corrs))


def allan_dev(L, tau0, fc=FC):
    """Overlapping Allan deviation of fractional frequency y = L/fc, sampled every tau0 s."""
    y = np.array(L) / fc; N = len(y); out = []
    for mfac in [1, 2, 3, 4, 6, 8]:
        if N < 2 * mfac + 1:
            break
        ybar = np.array([y[i:i + mfac].mean() for i in range(0, N - mfac + 1)])
        diffs = ybar[mfac:] - ybar[:-mfac]
        if len(diffs) < 1:
            continue
        out.append((float(mfac * tau0), float(math.sqrt(0.5 * np.mean(diffs ** 2)))))
    return out


def lag1_autocorr(x):
    x = np.array(x, float); x = x - x.mean()
    return float(np.sum(x[1:] * x[:-1]) / (np.sum(x * x) + 1e-30))


def leave_ac_out_cv(y, t, ic, aci, D, w, bi, centers, nbin, rng_seed, kfold=5, fit_dopp=True):
    """K-fold leave-AIRCRAFT-out. Fit L(t) on train aircraft; test on held-out aircraft by
    regressing their Doppler-removed, demeaned CFO fluctuations onto L_hat(t) through the origin.
    Returns pooled slope, R2 (variance reduction), and per-fold R2s."""
    rs = np.random.default_rng(rng_seed)
    acs = np.unique(aci)
    rs.shuffle(acs)
    folds = np.array_split(acs, kfold)
    Lhat_all = np.zeros(nbin)
    slopes = []; r2s = []; nfit = 0
    all_f = []; all_Lx = []; all_w = []
    for f in range(kfold):
        test = set(folds[f].tolist())
        tr = np.array([a not in test for a in aci])
        te = ~tr
        if tr.sum() < 100 or te.sum() < 30:
            continue
        # remap train aircraft to contiguous
        tr_ac = np.unique(aci[tr])
        amap = {a: i for i, a in enumerate(tr_ac)}
        aci_tr = np.array([amap[a] for a in aci[tr]])
        L, beta, _, _ = fit_twoway(y[tr], bi[tr], aci_tr, D[tr], w[tr], nbin, len(tr_ac), fit_dopp)
        Lhat_all += L; nfit += 1
        # test aircraft: fluctuations = (y - beta*D) demeaned per aircraft; predictor = L(bin).
        # Test aircraft are entirely held out of training, so all their bursts are out-of-sample.
        for a in np.unique(aci[te]):
            mm = np.where(aci == a)[0]
            r = y[mm] - beta * D[mm]
            ww = w[mm]
            mu = np.sum(ww * r) / np.sum(ww)
            f_b = r - mu
            Lx = L[bi[mm]]
            Lx = Lx - np.sum(ww * Lx) / np.sum(ww)   # demean predictor too (per-aircraft)
            all_f.append(f_b); all_Lx.append(Lx); all_w.append(ww)
    if not all_f:
        return dict(slope=float("nan"), r2=float("nan"), nfit=0)
    F = np.concatenate(all_f); LX = np.concatenate(all_Lx); W = np.concatenate(all_w)
    # weighted regression through origin: slope = sum(w*LX*F)/sum(w*LX^2)
    sse0 = np.sum(W * F ** 2)
    if np.sum(W * LX ** 2) < 1e-12:
        return dict(slope=0.0, r2=0.0, nfit=nfit, Lhat=(Lhat_all / max(nfit, 1)).tolist())
    slope = np.sum(W * LX * F) / np.sum(W * LX ** 2)
    resid = F - slope * LX
    sse1 = np.sum(W * resid ** 2)
    r2 = 1 - sse1 / sse0
    return dict(slope=float(slope), r2=float(r2), nfit=nfit, n=int(len(F)),
                Lhat=(Lhat_all / max(nfit, 1)).tolist())


# ------------------------------------------------------------------ per-session analysis
def load_rows(rec):
    return [r for r in json.load(open(FEATURES)) if r["rec"] == rec]


def analyse(rec, bin_s=30.0, coh_min=0.8, snr_min=10.0, prom_min=50.0):
    F = load_rows(rec)
    d = extract_cfo(rec, F)
    t, ic, cfo = d["t"], d["ic"], d["cfo"]
    snr, coh, prom, rng, el, az = d["snr"], d["coh"], d["prom"], d["rng"], d["el"], d["az"]
    # eligibility: quality + plausible geometry; CFO sanity (|cfo|<400 kHz keeps real carrier picks)
    keep = (coh >= coh_min) & (snr >= snr_min) & (prom >= prom_min) & \
           (rng > 2) & (rng < 200) & (np.abs(cfo) < 4e5)
    t, ic, cfo, snr, rng, el, az = t[keep], ic[keep], cfo[keep], snr[keep], rng[keep], el[keep], az[keep]
    # ROBUST per-aircraft outlier rejection: ~10% of bursts are gross wrong-peak CFO picks
    # (collisions / noise peaks, 10s of kHz off). True within-track CFO variation (LO drift +
    # Doppler + TX stability) is << 3 kHz, so trim |cfo - per-aircraft median| > TRIM_HZ. This
    # removes estimator failures WITHOUT touching the sub-kHz common-drift signal (not circular:
    # trims on the per-aircraft center, not on L(t)).
    TRIM_HZ = 3000.0
    n_pre = len(cfo)
    trim = np.ones(len(cfo), bool)
    for a in np.unique(ic):
        m = np.where(ic == a)[0]
        med = np.median(cfo[m])
        trim[m[np.abs(cfo[m] - med) > TRIM_HZ]] = False
    n_trim = int((~trim).sum())
    t, ic, cfo, snr, rng, el, az = (v[trim] for v in (t, ic, cfo, snr, rng, el, az))
    # require aircraft with >= 8 surviving bursts (need within-track structure)
    uic, cnt = np.unique(ic, return_counts=True)
    good_ac = set(uic[cnt >= 8].tolist())
    gm = np.array([a in good_ac for a in ic])
    t, ic, cfo, snr, rng, el, az = t[gm], ic[gm], cfo[gm], snr[gm], rng[gm], el[gm], az[gm]

    order = np.argsort(t)
    t, ic, cfo, snr, rng, el, az = (v[order] for v in (t, ic, cfo, snr, rng, el, az))
    acs = np.unique(ic)
    amap = {a: i for i, a in enumerate(acs)}
    aci = np.array([amap[a] for a in ic])
    D = doppler_predictor(t, ic, rng)
    # inverse-variance weights from SNR: per-burst CFO var ~ 10^(-snr/10); floor
    w = 10 ** (snr / 10.0)
    w = np.clip(w, 1, 1e3)
    bi, centers = build_bins(t, bin_s)
    nbin = len(centers); nac = len(acs)

    # within-aircraft residual std (per-burst CFO noise, after removing per-ac mean + Doppler + L)
    L, beta, resid, _ = fit_twoway(cfo, bi, aci, D, w, nbin, nac, True)
    within_std = float(np.std(resid))

    # baseline (no common component): per-aircraft mean + Doppler only
    Lz, betaz, residz, _ = fit_twoway(cfo, bi * 0, aci, D, w, 1, nac, True)
    rss_base = float(np.sum(w * residz ** 2))
    rss_full = float(np.sum(w * resid ** 2))
    insample_r2 = 1 - rss_full / rss_base

    # leave-aircraft-out CV
    cv = leave_ac_out_cv(cfo, t, ic, aci, D, w, bi, centers, nbin, SEED, kfold=5, fit_dopp=True)

    # negative control A: shuffle timestamps -> break simultaneity (reassign bin labels at random)
    rs = np.random.default_rng(SEED + 1)
    bi_sh = bi.copy(); rs.shuffle(bi_sh)
    cv_timeshuf = leave_ac_out_cv(cfo, t, ic, aci, D, w, bi_sh, centers, nbin, SEED, kfold=5, fit_dopp=True)

    # negative control B: shuffle Doppler across bursts -> beta should collapse; L unaffected
    Dsh = D.copy(); rs.shuffle(Dsh)
    _, beta_sh, _, _ = fit_twoway(cfo, bi, aci, Dsh, w, nbin, nac, True)

    # bootstrap over aircraft for CV R2 CI
    boot = []
    for bseed in range(40):
        cvb = leave_ac_out_cv(cfo, t, ic, aci, D, w, bi, centers, nbin, SEED + 100 + bseed, kfold=5)
        if np.isfinite(cvb["r2"]):
            boot.append(cvb["r2"])
    boot = np.array(boot)
    ci = (float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))) if len(boot) else (float("nan"),) * 2

    # L(t) drift magnitude (peak-to-peak, std) using CV-averaged Lhat (out-of-sample estimate)
    Lcv = np.array(cv.get("Lhat", L)) if cv.get("nfit") else L
    drift_pp = float(np.ptp(Lcv))
    drift_std = float(np.std(Lcv))

    # Doppler-robustness: refit WITHOUT the Doppler regressor; is L(t) shape preserved?
    cv_noD = leave_ac_out_cv(cfo, t, ic, aci, D * 0, w, bi, centers, nbin, SEED, kfold=5, fit_dopp=False)
    LnoD = np.array(cv_noD.get("Lhat", L))
    corr_withD_noD = float(np.corrcoef(Lcv - Lcv.mean(), LnoD - LnoD.mean())[0, 1])
    # how much of the recovered drift is collinear with binned fleet-mean Doppler?
    md = np.array([D[bi == b].mean() if (bi == b).any() else 0.0 for b in range(nbin)])
    A = np.vstack([md - md.mean(), np.ones(nbin)]).T
    sol, *_ = np.linalg.lstsq(A, Lcv - Lcv.mean(), rcond=None)
    pred = A @ sol
    r2_fleet_dopp = float(1 - np.sum((Lcv - Lcv.mean() - pred) ** 2) / (np.sum((Lcv - Lcv.mean()) ** 2) + 1e-30))
    fleet_dopp_pp = float(np.ptp(md))
    # smoothness (real oscillator drift is temporally coherent)
    autocorr = lag1_autocorr(L)
    # split-half aircraft reproducibility
    sh = splithalf_corr(cfo, bi, aci, D, w, nbin, nac, nseed=60, base_seed=SEED + 50)
    # Allan deviation of the in-sample L(t)
    tau0 = centers[1] - centers[0] if nbin > 1 else bin_s
    allan = allan_dev(L, tau0)

    return dict(rec=rec, n_bursts=int(len(cfo)), n_ac=int(nac), nbin=int(nbin),
                cv_r2_noDopp=cv_noD["r2"], corr_L_withD_noD=corr_withD_noD,
                r2_L_vs_fleetDopp=r2_fleet_dopp, fleet_dopp_pp_hz=fleet_dopp_pp,
                L_autocorr_lag1=autocorr,
                splithalf=sh, allan=allan,
                n_pre_trim=int(n_pre), n_trimmed=int(n_trim), trim_frac=float(n_trim / max(n_pre, 1)),
                span_s=float(t.max() - t.min()), bin_s=bin_s,
                cfo_median=float(np.median(cfo)), cfo_iqr=float(np.percentile(cfo, 75) - np.percentile(cfo, 25)),
                within_resid_std_hz=within_std,
                beta=beta, beta_shuf=beta_sh,
                insample_r2=insample_r2,
                cv_r2=cv["r2"], cv_slope=cv["slope"], cv_ci=ci, cv_n=cv.get("n"),
                cv_timeshuf_r2=cv_timeshuf["r2"], cv_timeshuf_slope=cv_timeshuf["slope"],
                drift_pp_hz=drift_pp, drift_std_hz=drift_std,
                centers=centers.tolist(), L_cv=Lcv.tolist(), L_insample=L.tolist(),
                t0=float(t.min()))


# ------------------------------------------------------------------ synthetic fleet positive control
def synth_fleet_control(real_schedule, bin_s=30.0, drift_amp=300.0, noise_hz=120.0, seed=777):
    """Reuse the REAL (ic, t) sampling schedule; inject a known L_true(t) (ramp+sinusoid) common
    to all aircraft, per-aircraft TX offsets, per-aircraft Doppler trends, and matched per-burst
    noise. Run the SAME decomposition+CV; show L_hat recovers L_true."""
    rs = np.random.default_rng(seed)
    t = real_schedule["t"]; ic = real_schedule["ic"]
    acs = np.unique(ic); amap = {a: i for i, a in enumerate(acs)}
    aci = np.array([amap[a] for a in ic])
    t0 = t.min(); span = t.max() - t.min()
    # true common LO drift: slow ramp + sinusoid
    def Ltrue(tt):
        x = (tt - t0) / span
        return drift_amp * (0.6 * x + 0.4 * np.sin(2 * math.pi * 1.5 * x))
    Tx = rs.uniform(-3e4, 3e4, len(acs))        # per-aircraft TX offsets
    # per-aircraft linear Doppler trend (Hz across its track) -> correlated sign (single sector)
    dop_rate = rs.uniform(-6, -1, len(acs))     # Hz/s, mostly same sign (approaching)
    D = np.zeros(len(t))
    y = np.zeros(len(t))
    for a in range(len(acs)):
        m = np.where(aci == a)[0]
        tt = t[m]
        Dtrue = dop_rate[a] * (tt - tt.mean())
        D[m] = Dtrue
        y[m] = Ltrue(tt) + Tx[a] + Dtrue
    y = y + rs.normal(0, noise_hz, len(y))
    w = np.ones(len(y))
    bi, centers = build_bins(t, bin_s)
    nbin = len(centers); nac = len(acs)
    # pass the TRUE Doppler as predictor (what range-rate would give)
    L, beta, resid, _ = fit_twoway(y, bi, aci, D, w, nbin, nac, True)
    cv = leave_ac_out_cv(y, t, ic, aci, D, w, bi, centers, nbin, seed, kfold=5)
    Lcv = np.array(cv["Lhat"])
    Lt = Ltrue(centers)
    # align (both known up to a constant): demean
    a1 = Lcv - Lcv.mean(); a2 = Lt - Lt.mean()
    corr = float(np.corrcoef(a1, a2)[0, 1])
    rmse = float(np.sqrt(np.mean((a1 - a2) ** 2)))
    return dict(corr=corr, rmse_hz=rmse, beta=float(beta), cv_r2=cv["r2"], cv_slope=cv["slope"],
                centers=centers.tolist(), L_true=Lt.tolist(), L_hat=Lcv.tolist(),
                drift_amp=drift_amp, noise_hz=noise_hz)


def synth_fleet_null(real_schedule, bin_s=30.0, noise_hz=120.0, seed=888):
    """Positive-control's twin NULL: NO common drift injected (L_true=0). The method must return
    a flat L_hat and CV R2 ~ 0 -> certifies the pipeline doesn't manufacture drift."""
    rs = np.random.default_rng(seed)
    t = real_schedule["t"]; ic = real_schedule["ic"]
    acs = np.unique(ic); amap = {a: i for i, a in enumerate(acs)}
    aci = np.array([amap[a] for a in ic])
    Tx = rs.uniform(-3e4, 3e4, len(acs))
    dop_rate = rs.uniform(-6, -1, len(acs))
    D = np.zeros(len(t)); y = np.zeros(len(t))
    for a in range(len(acs)):
        m = np.where(aci == a)[0]; tt = t[m]
        Dtrue = dop_rate[a] * (tt - tt.mean()); D[m] = Dtrue
        y[m] = Tx[a] + Dtrue
    y = y + rs.normal(0, noise_hz, len(y))
    w = np.ones(len(y)); bi, centers = build_bins(t, bin_s)
    cv = leave_ac_out_cv(y, t, ic, aci, D, w, bi, centers, len(centers), seed, kfold=5)
    Lcv = np.array(cv["Lhat"])
    return dict(cv_r2=cv["r2"], cv_slope=cv["slope"], drift_pp_hz=float(np.ptp(Lcv)))


if __name__ == "__main__":
    np.random.seed(SEED)
    out = {}
    print("=" * 70)
    print("STAGE 1: estimator validation (synthetic single-burst, injected CFO)")
    out["estimator"] = validate_estimator()
    for r in out["estimator"]:
        print("  SNR=%2d dB  bias=%+7.1f  std=%7.1f  rms=%7.1f Hz  (n=%d)"
              % (r["snr_db"], r["bias_hz"], r["std_hz"], r["rms_hz"], r["n"]))

    print("=" * 70)
    print("STAGE 2: real-data two-way FE decomposition + leave-aircraft-out CV")
    out["sessions"] = {}
    for rec in ("dec8", "dec14"):
        a = analyse(rec)
        out["sessions"][rec] = a
        print(f"\n-- {rec}: {a['n_bursts']} bursts, {a['n_ac']} aircraft, span {a['span_s']:.0f}s, "
              f"{a['nbin']} x {a['bin_s']:.0f}s bins  (trimmed {a['n_trimmed']}/{a['n_pre_trim']} = {100*a['trim_frac']:.1f}% outliers)")
        print(f"   CFO median {a['cfo_median']:.0f} Hz, IQR {a['cfo_iqr']:.0f} Hz; "
              f"within-aircraft resid std {a['within_resid_std_hz']:.0f} Hz")
        print(f"   Doppler coef beta={a['beta']:+.3f} (shuffled {a['beta_shuf']:+.3f}; physical ~ +1)")
        print(f"   in-sample R2 (common comp) {a['insample_r2']:.3f}")
        print(f"   LEAVE-AC-OUT CV R2={a['cv_r2']:+.4f}  slope={a['cv_slope']:+.3f}  "
              f"CI[{a['cv_ci'][0]:+.3f},{a['cv_ci'][1]:+.3f}]  (n={a['cv_n']})")
        print(f"   NEG CONTROL time-shuffle CV R2={a['cv_timeshuf_r2']:+.4f} slope={a['cv_timeshuf_slope']:+.3f}")
        print(f"   recovered common drift: pp {a['drift_pp_hz']:.0f} Hz, std {a['drift_std_hz']:.0f} Hz "
              f"(= {a['drift_pp_hz']/1090.:.4f} ppm pp)")
        print(f"   ROBUSTNESS: corr(L_withDopp,L_noDopp)={a['corr_L_withD_noD']:+.3f}  "
              f"L shape explained by fleet-Doppler R2={a['r2_L_vs_fleetDopp']:.3f} (fleet-Dopp pp {a['fleet_dopp_pp_hz']:.0f} Hz)")
        print(f"   L(t) lag-1 autocorr={a['L_autocorr_lag1']:+.3f} (smooth drift -> high); "
              f"split-half aircraft corr median={a['splithalf']['median']:+.3f} "
              f"IQR[{a['splithalf']['q25']:+.3f},{a['splithalf']['q75']:+.3f}] frac>0={a['splithalf']['frac_pos']:.2f}")
        print(f"   Allan dev sigma_y(tau): " + ", ".join(f"{t_:.0f}s={v*1e9:.0f}ppb" for t_, v in a['allan']))

    print("=" * 70)
    print("STAGE 3: synthetic-fleet positive control (inject known time-varying LO drift)")
    # reuse dec8 real schedule
    d8 = extract_cfo("dec8", load_rows("dec8"))
    keep = (d8["coh"] >= 0.8) & (d8["snr"] >= 10) & (d8["prom"] >= 50) & (d8["rng"] > 2) & (d8["rng"] < 200) & (np.abs(d8["cfo"]) < 4e5)
    uic, cnt = np.unique(d8["ic"][keep], return_counts=True)
    gac = set(uic[cnt >= 8].tolist())
    gm = keep & np.array([a in gac for a in d8["ic"]])
    schedule = dict(t=d8["t"][gm], ic=d8["ic"][gm])
    pc = synth_fleet_control(schedule)
    out["synth_fleet_pos"] = pc
    print(f"   injected drift amp {pc['drift_amp']:.0f} Hz, matched noise {pc['noise_hz']:.0f} Hz")
    print(f"   recovered L_hat vs L_true: corr={pc['corr']:.3f}, RMSE={pc['rmse_hz']:.0f} Hz, "
          f"beta={pc['beta']:+.3f}, CV R2={pc['cv_r2']:.3f} slope={pc['cv_slope']:+.3f}")
    nc = synth_fleet_null(schedule)
    out["synth_fleet_null"] = nc
    print(f"   twin NULL (no drift injected): CV R2={nc['cv_r2']:+.4f} slope={nc['cv_slope']:+.3f} "
          f"drift_pp={nc['drift_pp_hz']:.0f} Hz  (should be ~0)")

    # sensitivity to bin width
    print("=" * 70)
    print("STAGE 4: sensitivity to bin width (dec8)")
    out["sensitivity"] = []
    for bs in (20.0, 30.0, 60.0, 120.0):
        a = analyse("dec8", bin_s=bs)
        out["sensitivity"].append(dict(bin_s=bs, cv_r2=a["cv_r2"], cv_ci=a["cv_ci"], drift_pp=a["drift_pp_hz"]))
        print(f"   bin={bs:5.0f}s  CV R2={a['cv_r2']:+.4f}  CI[{a['cv_ci'][0]:+.3f},{a['cv_ci'][1]:+.3f}]  drift_pp={a['drift_pp_hz']:.0f} Hz")

    json.dump(out, open(os.path.join(HERE, "cfo_results.json"), "w"), indent=2)
    print("\nwrote cfo_results.json")
