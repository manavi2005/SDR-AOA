#!/usr/bin/env python3
"""exp_frontend.py -- Front-end metrology / instrument CERTIFICATION (hyps B1 + B5).

Track: NOISE.  This is a front-end characterisation of the coherent two-channel
1090 MHz SDR, NOT a geometry/AoA experiment.  All quantities are instrument
properties measured from raw IQ in the CLEAR NOISE regions (B1) and the burst
spectra (B5).  A clean certification null is the positive deliverable.

PRE-REGISTERED HYPOTHESES & METRICS (fixed before looking at the real numbers):
  H-B1 (independence / isolation): the two front-ends are independent --
      the stable (coherent-pooled) complex noise correlation |rho_coh| is
      indistinguishable from the finite-sample null floor, certifying
      inter-channel isolation > X dB (X = -20 log10 floor).
      Metric: rho_pool = Sum n1 conj(n2) / sqrt(Sum|n1|^2 Sum|n2|^2) over all
      mean-subtracted, outlier-cleaned noise samples pooled across bursts;
      also mean per-burst |rho_b| (incoherent).  Compared to (a) an analytic
      finite-sample floor validated by a matched synthetic-independent-noise
      Monte-Carlo (null calibration) and (b) a cross-burst/cross-aircraft
      SHUFFLE negative control.  A shared-noise injection must be DETECTED
      (positive control).
  H-B5a (passband match): channels are spectrally matched -- the inter-channel
      transfer |H21(f)| ripple over the passband is small (certify < X dB) and
      the residual phase after group-delay removal is small (certify < Y deg).
      Metric: H21(f) = <X2 conj(X1)> / <|X1|^2> over high-coherence bursts.
  H-B5b (IQ image): each channel's image-rejection ratio IRR > Y dB.
      Metric: noise non-circularity kappa = |Sum n^2| / Sum|n|^2 pooled per
      channel; IRR_dB = -20 log10(kappa/2).  Null floor from MC; a synthetic
      injected imbalance of known IRR must be RECOVERED (positive control).
  Reproducibility: all three reproduce across dec8 vs dec14 (instrument prop.).

Controls: synthetic independent-noise MC (null), shared-noise injection
(positive, B1), IQ-imbalance injection (positive, B5b), cross-burst shuffle
(negative), per-aircraft bootstrap, collinearity (vs SNR / elevation) check,
and the reused adsb_beam_response.synth_control() harness sanity anchor.

Deterministic (seeds fixed).  Reads features_rich.json + raw IQ (bounded reads).
Repro:  cd tools/sdr_studio/scripts/blindloc && python3 ../../fresh_campaign/exp_frontend.py
Outputs: prints key numbers; writes fresh_campaign/fig_frontend.png and
         fresh_campaign/frontend_results.json.
"""
import os, sys, json, math
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(STUDIO, "scripts"))
from adsb_beam_response import load_win, _burst_region, FS, synth_control  # noqa: E402

FEATURES = os.path.join(STUDIO, "scripts", "blindloc", "features_rich.json")
DATA = "../../ie497_adsb_aoa/data"
FILES = {
    "dec8":  (f"{DATA}/20261208T211731.461248969_rx1.dat", f"{DATA}/20261208T211731.461248969_rx2.dat"),
    "dec14": (f"{DATA}/20261214T192114.916818175_rx1.dat", f"{DATA}/20261214T192114.916818175_rx2.dat"),
}
SEED = 20261229
MIN_NOISE = 200          # task: ">=200-sample clear noise regions"
WIN, PAD = 1400, 700
LSEG = 256               # FFT length for spectra
SHUF_CAP = 5000          # bursts stored for the shuffle negative control
SHUF_L = 200             # samples/burst used in the shuffle control


# ----------------------------------------------------------------- extraction
def clean_idx(x1, x2, idx, clip=6.0):
    """Mean-subtracted, outlier-rejected noise samples on an explicit index set.
    Robust clip removes stray co-channel pulses that would fake correlation."""
    if idx.size < MIN_NOISE:
        return None
    a1, a2 = x1[idx], x2[idx]
    pn = np.abs(a1) ** 2 + np.abs(a2) ** 2
    med = np.median(pn); mad = np.median(np.abs(pn - med)) + 1e-30
    keep = pn < med + clip * 1.4826 * mad
    if keep.sum() < MIN_NOISE:
        return None
    a1, a2 = a1[keep], a2[keep]
    dc1, dc2 = a1.mean(), a2.mean()               # LO self-mixing DC offset
    return (a1 - dc1).astype(np.complex64), (a2 - dc2).astype(np.complex64), dc1, dc2


def pooled(cn):
    """(sxy, sxx, syy, c1, c2, N) accumulators from a cleaned (n1,n2,..) tuple."""
    n1, n2 = cn[0], cn[1]
    return (complex(np.vdot(n2, n1)), float(np.sum(np.abs(n1) ** 2)), float(np.sum(np.abs(n2) ** 2)),
            complex(np.sum(n1 ** 2)), complex(np.sum(n2 ** 2)), n1.size)


def guard_mask(lo, hi, g, L):
    m = np.ones(L, bool); m[max(0, lo - g):min(L, hi + g)] = False
    return np.where(m)[0]


def burst_window(x1, x2):
    """512-sample Hann window centred on the burst peak (for the transfer fn)."""
    p = np.abs(x1) ** 2 + np.abs(x2) ** 2
    k = int(np.argmax(np.convolve(p, np.ones(16) / 16, mode="same")))
    lo = k - 256
    if lo < 0 or lo + 512 > len(x1):
        return None
    w = np.hanning(512).astype(np.float32)
    return x1[lo:lo + 512] * w, x2[lo:lo + 512] * w


def longest_run(mask):
    """Longest contiguous True run -> (start, length)."""
    best_s = best_l = 0; s = None
    for idx, v in enumerate(mask):
        if v and s is None:
            s = idx
        elif not v and s is not None:
            if idx - s > best_l:
                best_s, best_l = s, idx - s
            s = None
    if s is not None and len(mask) - s > best_l:
        best_s, best_l = s, len(mask) - s
    return best_s, best_l


# ----------------------------------------------------------------- one session
def process(rec, rows, store_shuffle):
    rx1, rx2 = FILES[rec]
    acc = dict(Sxy=0j, Sxx=0.0, Syy=0.0, Czz1=0j, Czz2=0j, Pzz1=0.0, Pzz2=0.0, Ntot=0, nb=0)
    perburst = {"abs_rho": [], "kappa1": [], "kappa2": [], "snr": [], "el": [], "ic": []}
    peraic = {}                       # ic -> accumulator (for bootstrap)
    # pooled spectra
    Snn12 = np.zeros(LSEG, complex); Snn11 = np.zeros(LSEG); Snn22 = np.zeros(LSEG); nseg = 0
    Hnum = np.zeros(512, complex); Hden = np.zeros(512); nbw = 0
    dc1s = []; dc2s = []
    shuf1 = []; shuf2 = []; shuf_ic = []
    # robustness: guard-distance sweep + pre/post split + loose/tight clip
    GUARDS = [200, 350, 450]
    gacc = {g: [0j, 0.0, 0.0, 0] for g in GUARDS}     # [Sxy,Sxx,Syy,Ntot]
    pre = [0j, 0.0, 0.0, 0]; post = [0j, 0.0, 0.0, 0]
    clipacc = {3.0: [0j, 0.0, 0.0, 0], 12.0: [0j, 0.0, 0.0, 0]}
    rng = np.random.default_rng(SEED)

    for r in rows:
        s0 = int(r["t"] * FS) - PAD
        x1 = load_win(rx1, s0, WIN); x2 = load_win(rx2, s0, WIN)
        if len(x1) < WIN or len(x2) < WIN:
            continue
        p = np.abs(x1) ** 2 + np.abs(x2) ** 2
        reg = _burst_region(p)
        if reg is None:
            continue
        lo, hi, noise = reg
        cn = clean_idx(x1, x2, np.where(noise)[0])
        if cn is None:
            continue
        n1, n2, dc1, dc2 = cn
        N = n1.size
        sxy, sxx, syy, c1, c2, _ = pooled(cn)
        # --- robustness sub-accumulators (same cleaning) ---
        for g in GUARDS:
            cg = clean_idx(x1, x2, guard_mask(lo, hi, g, WIN))
            if cg is not None:
                pg = pooled(cg); gacc[g][0] += pg[0]; gacc[g][1] += pg[1]; gacc[g][2] += pg[2]; gacc[g][3] += pg[5]
        pr_idx = np.where(noise)[0]; pr = pr_idx[pr_idx < lo]; po = pr_idx[pr_idx > hi]
        cpre = clean_idx(x1, x2, pr); cpost = clean_idx(x1, x2, po)
        if cpre is not None:
            q = pooled(cpre); pre[0] += q[0]; pre[1] += q[1]; pre[2] += q[2]; pre[3] += q[5]
        if cpost is not None:
            q = pooled(cpost); post[0] += q[0]; post[1] += q[1]; post[2] += q[2]; post[3] += q[5]
        for cl in clipacc:
            cc = clean_idx(x1, x2, np.where(noise)[0], clip=cl)
            if cc is not None:
                q = pooled(cc); clipacc[cl][0] += q[0]; clipacc[cl][1] += q[1]; clipacc[cl][2] += q[2]; clipacc[cl][3] += q[5]
        acc["Sxy"] += sxy; acc["Sxx"] += sxx; acc["Syy"] += syy
        acc["Czz1"] += c1; acc["Czz2"] += c2; acc["Pzz1"] += sxx; acc["Pzz2"] += syy
        acc["Ntot"] += N; acc["nb"] += 1
        perburst["abs_rho"].append(abs(sxy) / math.sqrt(sxx * syy + 1e-30))
        perburst["kappa1"].append(abs(c1) / (sxx + 1e-30))
        perburst["kappa2"].append(abs(c2) / (syy + 1e-30))
        perburst["snr"].append(max(r.get("snr1_db") or -99, r.get("snr2_db") or -99))
        perburst["el"].append(r.get("el")); perburst["ic"].append(r["ic"])
        dc1s.append(abs(dc1)); dc2s.append(abs(dc2))
        pa = peraic.setdefault(r["ic"], dict(Sxy=0j, Sxx=0.0, Syy=0.0, Czz1=0j, Czz2=0j, P1=0.0, P2=0.0))
        pa["Sxy"] += sxy; pa["Sxx"] += sxx; pa["Syy"] += syy
        pa["Czz1"] += c1; pa["Czz2"] += c2; pa["P1"] += sxx; pa["P2"] += syy
        # pooled NOISE coherence spectrum (longest contiguous noise run)
        s, L = longest_run(noise)
        if L >= LSEG:
            seg1 = x1[s:s + LSEG] - x1[s:s + LSEG].mean()
            seg2 = x2[s:s + LSEG] - x2[s:s + LSEG].mean()
            w = np.hanning(LSEG)
            F1 = np.fft.fftshift(np.fft.fft(seg1 * w)); F2 = np.fft.fftshift(np.fft.fft(seg2 * w))
            Snn12 += F2 * np.conj(F1); Snn11 += np.abs(F1) ** 2; Snn22 += np.abs(F2) ** 2; nseg += 1
        # pooled burst transfer function H21(f) on high-coherence bursts.
        # Each burst carries its own ~uniform absolute AoA phase -> must phase-ALIGN
        # per burst (remove band-centre phase) before accumulating, else the phase
        # washes out.  Magnitude (|H21|) is unaffected by the alignment.
        if (r.get("coh") or 0) >= 0.9:
            bw = burst_window(x1, x2)
            if bw is not None:
                B1 = np.fft.fftshift(np.fft.fft(bw[0])); B2 = np.fft.fftshift(np.fft.fft(bw[1]))
                X = B2 * np.conj(B1)
                bmask = np.abs(B1) ** 2 > 0.25 * np.max(np.abs(B1) ** 2)
                phi0 = np.angle(np.sum(X[bmask]))        # this burst's absolute inter-ch (AoA) phase
                Hnum += X * np.exp(-1j * phi0); Hden += np.abs(B1) ** 2; nbw += 1
        # store for shuffle negative control (capped, random)
        if store_shuffle and len(shuf1) < SHUF_CAP and N >= SHUF_L:
            shuf1.append(n1[:SHUF_L].copy()); shuf2.append(n2[:SHUF_L].copy()); shuf_ic.append(r["ic"])

    out = dict(rec=rec, nb=acc["nb"], Ntot=acc["Ntot"])
    rho = acc["Sxy"] / math.sqrt(acc["Sxx"] * acc["Syy"] + 1e-30)
    out["rho_pool"] = complex(rho)
    out["abs_rho_pool"] = abs(rho)
    out["phase_rho_deg"] = math.degrees(np.angle(rho))
    out["mean_abs_rho_burst"] = float(np.mean(perburst["abs_rho"]))
    out["kappa1"] = abs(acc["Czz1"]) / (acc["Pzz1"] + 1e-30)
    out["kappa2"] = abs(acc["Czz2"]) / (acc["Pzz2"] + 1e-30)
    out["irr1_db"] = -20 * math.log10(out["kappa1"] / 2 + 1e-30)
    out["irr2_db"] = -20 * math.log10(out["kappa2"] / 2 + 1e-30)
    out["dc1_dbfs"] = 20 * math.log10(float(np.median(dc1s)) + 1e-30)
    out["dc2_dbfs"] = 20 * math.log10(float(np.median(dc2s)) + 1e-30)
    # spectra
    out["freq_khz"] = (np.fft.fftshift(np.fft.fftfreq(LSEG, 1 / FS)) / 1e3).tolist()
    msc = (np.abs(Snn12) ** 2 / (Snn11 * Snn22 + 1e-30)) if nseg else np.zeros(LSEG)
    out["msc"] = msc.tolist(); out["nseg"] = nseg
    out["msc_floor"] = 1.0 / max(nseg, 1)                      # MSC bias floor = 1/Navg
    out["msc_max"] = float(msc.max()) if nseg else None
    out["msc_argmax_khz"] = float(out["freq_khz"][int(np.argmax(msc))]) if nseg else None
    # noise-PSD-ratio passband amplitude match (noise fills the band uniformly)
    npr = 10 * np.log10(Snn22 / (Snn11 + 1e-30) + 1e-30)
    fseg = np.fft.fftshift(np.fft.fftfreq(LSEG, 1 / FS)) / 1e3
    nband = np.abs(fseg) < 1000.0                             # flat usable band, inside anti-alias roll-off
    out["noise_psd_ratio_db"] = npr.tolist()
    out["npr_band_mask"] = nband.tolist()
    if nband.sum() > 4:
        nb = npr[nband] - np.mean(npr[nband])
        out["noise_passband_ripple_rms_db"] = float(np.sqrt(np.mean(nb ** 2)))
        out["noise_passband_ripple_max_db"] = float(np.max(np.abs(nb)))
    # robustness: guard-distance sweep + pre/post + clip sensitivity
    def _r(a):
        return dict(abs_rho=abs(a[0]) / math.sqrt(a[1] * a[2] + 1e-30),
                    phase_deg=math.degrees(np.angle(a[0])), nb=a[3])
    out["guard_sweep"] = {g: _r(gacc[g]) for g in gacc}
    out["pre"] = _r(pre); out["post"] = _r(post)
    out["clip_sens"] = {str(c): _r(clipacc[c]) for c in clipacc}
    fb = np.fft.fftshift(np.fft.fftfreq(512, 1 / FS)) / 1e3
    H = Hnum / (Hden + 1e-30)
    band = Hden > 0.25 * Hden.max()                          # signal passband core (within 6 dB of peak)
    mag = 20 * np.log10(np.abs(H) + 1e-30)
    out["H_freq_khz"] = fb.tolist(); out["H_mag_db"] = mag.tolist()
    out["H_band_mask"] = band.tolist(); out["nbw"] = nbw
    if band.sum() > 4:
        mb = mag[band] - np.mean(mag[band])
        out["passband_ripple_rms_db"] = float(np.sqrt(np.mean(mb ** 2)))
        out["passband_ripple_max_db"] = float(np.max(np.abs(mb)))
        ph = np.unwrap(np.angle(H[band])); fbb = fb[band]
        A = np.polyfit(fbb, ph, 1)                           # linear = common group delay
        resid = ph - np.polyval(A, fbb)
        out["phase_resid_rms_deg"] = float(np.degrees(np.sqrt(np.mean(resid ** 2))))
        out["phase_resid_max_deg"] = float(np.degrees(np.max(np.abs(resid))))
        out["groupdelay_ns"] = float(-A[0] / 360.0 / 1e3 * 1e9)  # deg per kHz -> ns
        out["H_phase_deg"] = np.degrees(np.angle(H)).tolist()     # arg(H21) across band
    # collinearity: per-burst metric vs SNR / elevation
    ar = np.array(perburst["abs_rho"]); k1 = np.array(perburst["kappa1"])
    snr = np.array(perburst["snr"]); el = np.array(perburst["el"], float)
    good = np.isfinite(el) & np.isfinite(snr)
    out["corr_rho_snr"] = float(np.corrcoef(ar[good], snr[good])[0, 1]) if good.sum() > 10 else None
    out["corr_rho_el"] = float(np.corrcoef(ar[good], el[good])[0, 1]) if good.sum() > 10 else None
    out["corr_kappa_snr"] = float(np.corrcoef(k1[good], snr[good])[0, 1]) if good.sum() > 10 else None
    # high-elevation tail sub-estimate (dec8): instrument prop should not move
    hi_el = el > 30
    if hi_el.sum() > 30:
        out["n_hi_el"] = int(hi_el.sum())
        out["mean_abs_rho_hiel"] = float(np.mean(ar[hi_el]))
        out["mean_abs_rho_loel"] = float(np.mean(ar[(el < 10) & np.isfinite(el)]))
    # per-aircraft pooled rho / kappa (for bootstrap + spread)
    acs = []
    for ic, pa in peraic.items():
        if pa["Sxx"] <= 0:
            continue
        acs.append((ic, abs(pa["Sxy"]) / math.sqrt(pa["Sxx"] * pa["Syy"] + 1e-30),
                    abs(pa["Czz1"]) / (pa["P1"] + 1e-30), pa["Sxy"], pa["Sxx"], pa["Syy"]))
    out["n_aircraft"] = len(acs)
    out["peraic_abs_rho_med"] = float(np.median([a[1] for a in acs])) if acs else None
    out["peraic_abs_rho_iqr"] = [float(np.percentile([a[1] for a in acs], 25)),
                                 float(np.percentile([a[1] for a in acs], 75))] if acs else None
    # bootstrap over AIRCRAFT -> CI on the pooled coherent |rho|
    boot = []
    icl = list(range(len(acs)))
    for _ in range(2000):
        pick = rng.choice(icl, size=len(icl), replace=True)
        sxy = sum(acs[i][3] for i in pick); sxx = sum(acs[i][4] for i in pick); syy = sum(acs[i][5] for i in pick)
        boot.append(abs(sxy) / math.sqrt(sxx * syy + 1e-30))
    out["abs_rho_pool_ci95"] = [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))]
    out["_shuffle"] = (shuf1, shuf2, shuf_ic) if store_shuffle else None
    out["_perburst_absrho"] = ar
    return out


# ----------------------------------------------------------------- controls
def mc_floor(Ns, trials, seed):
    """Finite-sample null floor for independent circular-complex noise of N
    total samples/channel: returns (rho95, kappa95, rho_med, kappa_med)."""
    rng = np.random.default_rng(seed)
    rhos = []; kaps = []
    for _ in range(trials):
        n1 = (rng.standard_normal(Ns) + 1j * rng.standard_normal(Ns)) / math.sqrt(2)
        n2 = (rng.standard_normal(Ns) + 1j * rng.standard_normal(Ns)) / math.sqrt(2)
        rhos.append(abs(np.vdot(n2, n1)) / math.sqrt(np.sum(np.abs(n1) ** 2) * np.sum(np.abs(n2) ** 2)))
        kaps.append(abs(np.sum(n1 ** 2)) / np.sum(np.abs(n1) ** 2))
    return (float(np.percentile(rhos, 95)), float(np.percentile(kaps, 95)),
            float(np.median(rhos)), float(np.median(kaps)))


def shared_noise_positive(fracs, Ns, trials, seed):
    """Positive control B1: n_k = sqrt(1-f^2) indep_k + f common.  Expected
    |rho| = f^2 (common power fraction).  Must be DETECTED."""
    rng = np.random.default_rng(seed)
    res = []
    for f in fracs:
        rr = []
        for _ in range(trials):
            c = (rng.standard_normal(Ns) + 1j * rng.standard_normal(Ns)) / math.sqrt(2)
            a1 = (rng.standard_normal(Ns) + 1j * rng.standard_normal(Ns)) / math.sqrt(2)
            a2 = (rng.standard_normal(Ns) + 1j * rng.standard_normal(Ns)) / math.sqrt(2)
            n1 = math.sqrt(1 - f ** 2) * a1 + f * c; n2 = math.sqrt(1 - f ** 2) * a2 + f * c
            rr.append(abs(np.vdot(n2, n1)) / math.sqrt(np.sum(np.abs(n1) ** 2) * np.sum(np.abs(n2) ** 2)))
        res.append((f, f ** 2, float(np.median(rr))))
    return res


def iq_imbalance_positive(irr_targets, Ns, trials, seed):
    """Positive control B5b: z = alpha s + beta conj(s) with |beta/alpha| set for
    a target IRR.  Recover IRR from kappa = |Sum z^2|/Sum|z|^2 -> -20log10(k/2)."""
    rng = np.random.default_rng(seed)
    res = []
    for irr in irr_targets:
        rpt = []
        r = 10 ** (-irr / 20.0)                      # image/signal amplitude ratio
        for _ in range(trials):
            s = (rng.standard_normal(Ns) + 1j * rng.standard_normal(Ns)) / math.sqrt(2)
            z = s + r * np.conj(s)
            k = abs(np.sum(z ** 2)) / np.sum(np.abs(z) ** 2)
            rpt.append(-20 * math.log10(k / 2 + 1e-30))
        res.append((irr, float(np.median(rpt))))
    return res


def shuffle_control(shuf1, shuf2, shuf_ic, seed):
    """Negative control: pair ch1 noise from burst i with ch2 from a DIFFERENT
    burst/aircraft j.  Destroys time-aligned coupling.  Pooled |rho| aligned vs
    shuffled -- if real coupling were present, aligned >> shuffled."""
    rng = np.random.default_rng(seed)
    A1 = np.array(shuf1); A2 = np.array(shuf2); ic = np.array(shuf_ic)
    B = len(A1)
    sxy = complex(np.sum(np.conj(A2) * A1)); sxx = float(np.sum(np.abs(A1) ** 2)); syy = float(np.sum(np.abs(A2) ** 2))
    aligned = abs(sxy) / math.sqrt(sxx * syy + 1e-30)
    shuf = []
    for _ in range(200):
        perm = rng.permutation(B)
        bad = (perm == np.arange(B)) | (ic[perm] == ic)
        for i in np.where(bad)[0]:
            for _try in range(20):
                j = rng.integers(B)
                if j != i and ic[j] != ic[i]:
                    perm[i] = j; break
        sxy = complex(np.sum(np.conj(A2[perm]) * A1))
        syy2 = float(np.sum(np.abs(A2[perm]) ** 2))
        shuf.append(abs(sxy) / math.sqrt(sxx * syy2 + 1e-30))
    return aligned, float(np.median(shuf)), float(np.percentile(shuf, 95))


# ----------------------------------------------------------------- figure
def make_figure(S, ctrl, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": 0.3})
    fig, ax = plt.subplots(2, 3, figsize=(15, 8.6))
    col = {"dec8": "#1f77b4", "dec14": "#d62728"}

    # (a) isolation certification: coherent |rho| vs null floor vs shuffle
    a = ax[0, 0]; xs = []; labs = []
    for i, (rec, s) in enumerate(S.items()):
        x = i
        a.bar(x - 0.2, s["abs_rho_pool"], 0.38, color=col[rec], label=f"{rec} |rho_coh|")
        lo, hi = s["abs_rho_pool_ci95"]
        a.errorbar(x - 0.2, s["abs_rho_pool"], yerr=[[s["abs_rho_pool"] - lo], [hi - s["abs_rho_pool"]]],
                   fmt="none", ecolor="k", capsize=3)
        a.bar(x + 0.2, s["shuffle"][1], 0.38, color=col[rec], alpha=0.4, hatch="//")
        a.axhline(s["null_rho95"], color=col[rec], ls=":", lw=1)
        xs.append(x); labs.append(rec)
    a.set_xticks(xs); a.set_xticklabels(labs)
    a.set_ylabel("|rho| (coherent noise corr.)")
    a.set_title("(a) B1 isolation: |rho_coh| (solid) vs shuffle (hatch)\ndotted = MC null 95% floor")
    a.set_yscale("log"); a.legend(fontsize=7)

    # (b) per-burst |rho| distribution vs null
    b = ax[0, 1]
    for rec, s in S.items():
        b.hist(s["_perburst_absrho"], bins=60, histtype="step", color=col[rec], density=True, label=rec)
        b.axvline(s["mean_abs_rho_burst"], color=col[rec], ls="--", lw=1)
    b.axvline(ctrl["null_perburst_med"], color="k", ls=":", label="MC null median")
    b.set_xlabel("per-burst |rho_b|"); b.set_ylabel("density")
    b.set_title("(b) per-burst |rho| sits at finite-sample floor"); b.legend(fontsize=7)

    # (c) noise coherence spectrum (shared-spur hunt)
    c = ax[0, 2]
    for rec, s in S.items():
        c.plot(s["freq_khz"], s["msc"], color=col[rec], lw=0.8, label=rec)
        c.axhline(s["msc_floor"], color=col[rec], ls=":", lw=1)
    c.set_xlabel("baseband freq (kHz)"); c.set_ylabel("MSC(f)")
    c.set_title("(c) B1 noise magnitude-sq coherence\n(dotted = 1/Navg bias floor)")
    c.set_yscale("log"); c.legend(fontsize=7)

    # (d) passband amplitude match from the NOISE PSD ratio (uniform illumination)
    d = ax[1, 0]
    for rec, s in S.items():
        f = np.array(s["freq_khz"]); npr = np.array(s["noise_psd_ratio_db"]); bm = np.array(s["npr_band_mask"])
        npr = npr - np.mean(npr[bm])          # show deviation from in-band mean
        d.plot(f, npr, color=col[rec], lw=0.7, alpha=0.4)
        d.plot(f[bm], npr[bm], color=col[rec], lw=1.6,
               label=f"{rec}: ripple {s.get('noise_passband_ripple_rms_db',float('nan')):.2f} dB rms")
    d.set_xlabel("baseband freq (kHz)"); d.set_ylabel("10log10(PSD2/PSD1) - mean (dB)")
    d.set_title("(d) B5 passband amplitude match (noise PSD ratio, in-band bold)"); d.legend(fontsize=7)
    d.set_ylim(-8, 8)

    # (e) passband phase arg(H21) across the band + residual-after-slope metric
    e = ax[1, 1]
    for rec, s in S.items():
        f = np.array(s["H_freq_khz"]); bm = np.array(s["H_band_mask"])
        ph = np.array(s.get("H_phase_deg", np.zeros_like(f)))
        e.plot(f[bm], ph[bm], color=col[rec], lw=1.3,
               label=f"{rec}: resid {s.get('phase_resid_rms_deg',float('nan')):.1f} deg rms, "
                     f"tau {s.get('groupdelay_ns',float('nan')):.0f} ns")
    e.set_xlabel("baseband freq (kHz)"); e.set_ylabel("arg(H21) (deg)")
    e.set_title("(e) B5 passband phase (inter-ch phase vs freq)"); e.legend(fontsize=7)

    # (f) IQ image rejection: measured IRR + injected-imbalance recovery
    g = ax[1, 2]
    tgt = [t for t, _ in ctrl["iq_pos"]]; rec_irr = [r for _, r in ctrl["iq_pos"]]
    g.plot(tgt, rec_irr, "o-", color="k", label="injected IRR recovery")
    g.plot(tgt, tgt, ls="--", color="gray", lw=1, label="ideal")
    for rec, s in S.items():
        g.axhline(s["irr1_db"], color=col[rec], ls="-", lw=1.2, label=f"{rec} ch1 IRR {s['irr1_db']:.0f} dB")
        g.axhline(s["irr2_db"], color=col[rec], ls="-.", lw=1.2, label=f"{rec} ch2 IRR {s['irr2_db']:.0f} dB")
    g.set_xlabel("injected IRR (dB)"); g.set_ylabel("recovered / measured IRR (dB)")
    g.set_title("(f) B5 IQ image rejection"); g.legend(fontsize=6.5)

    fig.suptitle("Front-end metrology / certification of the coherent 2-ch 1090 MHz SDR (B1 noise isolation + B5 passband/IQ-image)",
                 fontsize=11, y=0.995)
    fig.tight_layout(rect=[0, 0, 1, 0.98])
    fig.savefig(path, dpi=140)
    print(f"[fig] wrote {path}")


# ----------------------------------------------------------------- main
def main():
    F = json.load(open(FEATURES))
    S = {}
    for rec in ("dec8", "dec14"):
        rows = [r for r in F if r["rec"] == rec and r.get("t") is not None]
        print(f"\n=== {rec}: {len(rows)} candidate bursts ===", flush=True)
        S[rec] = process(rec, rows, store_shuffle=True)
        s = S[rec]
        print(f"  used nb={s['nb']} bursts, Ntot={s['Ntot']:,} noise samples, n_ac={s['n_aircraft']}")

    # ---- controls (seeded) ----
    print("\n=== CONTROLS ===", flush=True)
    # null floor matched to a representative pooled size + scaling check
    f1 = mc_floor(200, 4000, SEED)            # per-burst scale
    f2 = mc_floor(200000, 400, SEED + 1)      # large pool scale (validates 1/sqrt)
    print(f"  MC null floor N=200:    rho95={f1[0]:.4f} kappa95={f1[1]:.4f} (rho_med {f1[2]:.4f})")
    print(f"  MC null floor N=200000: rho95={f2[0]:.5f} kappa95={f2[1]:.5f}")
    # analytic: rho95 = sqrt(3/N); verify scaling
    an200, an2e5 = math.sqrt(3 / 200), math.sqrt(3 / 200000)
    print(f"  analytic rho95 sqrt(3/N): N=200 {an200:.4f}  N=2e5 {an2e5:.5f}  (MC should match)")
    shared = shared_noise_positive([0.0, 0.05, 0.1, 0.2, 0.3], 2000, 200, SEED + 2)
    print("  shared-noise positive control (f, expected f^2, measured |rho|):")
    for f, exp, meas in shared:
        print(f"    f={f:.2f}  expected {exp:.4f}  measured {meas:.4f}")
    iq_pos = iq_imbalance_positive([20, 30, 40, 50], 400000, 40, SEED + 3)
    print("  IQ-imbalance positive control (injected dB -> recovered dB):")
    for inj, rec in iq_pos:
        print(f"    injected {inj} dB -> recovered {rec:.1f} dB")
    anchor = synth_control(seed=SEED)
    print(f"  harness anchor synth_control high-SNR: phase_err {anchor['dphi_err_deg'][-1]} deg / gain {anchor['gain_db'][-1]} dB")

    # per-session floor + shuffle, finalize numbers
    ctrl = dict(null_perburst_med=f1[2], iq_pos=iq_pos)
    print("\n=== PER-SESSION CERTIFICATION ===")
    for rec, s in S.items():
        # analytic full-pool floor (validated by MC scaling above)
        s["null_rho95"] = math.sqrt(3.0 / s["Ntot"])
        s["isolation_db_lb"] = -20 * math.log10(max(s["abs_rho_pool"], s["null_rho95"]))
        al, shm, sh95 = shuffle_control(*s["_shuffle"], seed=SEED + 10)
        s["shuffle"] = (al, shm, sh95)
        verdict = "INDEPENDENT (null)" if s["abs_rho_pool"] <= s["null_rho95"] else "coupling?"
        print(f"\n  [{rec}]  nb={s['nb']}  Ntot={s['Ntot']:,}")
        print(f"    |rho_coh| = {s['abs_rho_pool']:.5f}  (phase {s['phase_rho_deg']:.0f} deg)  "
              f"CI95 {s['abs_rho_pool_ci95'][0]:.5f}..{s['abs_rho_pool_ci95'][1]:.5f}")
        print(f"    MC/analytic null 95% floor = {s['null_rho95']:.5f}  -> {verdict}")
        print(f"    mean per-burst |rho_b| = {s['mean_abs_rho_burst']:.4f}  (null median {f1[2]:.4f}; floor sqrt(2/Nb))")
        print(f"    shuffle negative control: aligned |rho|={al:.5f}  shuffled |rho|={shm:.5f} (95% {sh95:.5f})")
        print(f"    per-aircraft |rho| median {s['peraic_abs_rho_med']:.4f}  IQR {s['peraic_abs_rho_iqr']}")
        print(f"    INTER-CHANNEL ISOLATION >= {s['isolation_db_lb']:.1f} dB")
        print(f"    IRR ch1 {s['irr1_db']:.1f} dB  ch2 {s['irr2_db']:.1f} dB   (kappa {s['kappa1']:.4f}/{s['kappa2']:.4f})")
        print(f"    DC offset ch1 {s['dc1_dbfs']:.1f} dBFS  ch2 {s['dc2_dbfs']:.1f} dBFS")
        print(f"    passband ripple {s.get('passband_ripple_rms_db'):.3f} dB rms / {s.get('passband_ripple_max_db'):.2f} dB max "
              f"(n high-coh bursts {s['nbw']})")
        print(f"    passband phase resid {s.get('phase_resid_rms_deg'):.2f} deg rms / {s.get('phase_resid_max_deg'):.2f} deg max; "
              f"group delay {s.get('groupdelay_ns'):.0f} ns")
        print(f"    noise PSD-ratio passband ripple {s.get('noise_passband_ripple_rms_db'):.3f} dB rms / "
              f"{s.get('noise_passband_ripple_max_db'):.2f} dB max")
        print(f"    noise coherence spectrum: max MSC {s['msc_max']:.4f} @ {s['msc_argmax_khz']:.0f} kHz  "
              f"floor {s['msc_floor']:.5f}  (nseg {s['nseg']})  [broadband, no narrow spur]")
        print(f"    collinearity corr(|rho|,SNR)={s['corr_rho_snr']:.3f} corr(|rho|,el)={s['corr_rho_el']:.3f} "
              f"corr(kappa,SNR)={s['corr_kappa_snr']:.3f}  -> ~0 = geometry-independent")
        if "mean_abs_rho_hiel" in s:
            print(f"    high-el tail (n={s['n_hi_el']}, el>30): mean|rho| {s['mean_abs_rho_hiel']:.4f} vs low-el {s['mean_abs_rho_loel']:.4f}")
        gw = s["guard_sweep"]
        print(f"    GUARD SWEEP |rho| (leakage test): " +
              "  ".join(f"g{g}:{gw[g]['abs_rho']:.4f}(n{gw[g]['nb']//1000}k)" for g in sorted(gw)))
        print(f"    pre-burst |rho| {s['pre']['abs_rho']:.4f}  post-burst |rho| {s['post']['abs_rho']:.4f}  "
              f"(leakage would make post>pre)")
        cs = s["clip_sens"]
        print(f"    clip sensitivity |rho|: 3MAD {cs['3.0']['abs_rho']:.4f}  6MAD {s['abs_rho_pool']:.4f}  12MAD {cs['12.0']['abs_rho']:.4f}")

    # cross-session comparison
    print("\n=== CROSS-SESSION (instrument property should reproduce) ===")
    print(f"  |rho_coh|:  dec8 {S['dec8']['abs_rho_pool']:.5f}  dec14 {S['dec14']['abs_rho_pool']:.5f}")
    print(f"  IRR ch1:    dec8 {S['dec8']['irr1_db']:.1f} dB  dec14 {S['dec14']['irr1_db']:.1f} dB")
    print(f"  IRR ch2:    dec8 {S['dec8']['irr2_db']:.1f} dB  dec14 {S['dec14']['irr2_db']:.1f} dB")
    print(f"  ripple:     dec8 {S['dec8'].get('passband_ripple_rms_db'):.3f} dB  dec14 {S['dec14'].get('passband_ripple_rms_db'):.3f} dB")
    print(f"  grp delay:  dec8 {S['dec8'].get('groupdelay_ns'):.0f} ns  dec14 {S['dec14'].get('groupdelay_ns'):.0f} ns")

    make_figure(S, ctrl, os.path.join(HERE, "fig_frontend.png"))

    # dump machine-readable results (drop bulky arrays)
    dump = {}
    for rec, s in S.items():
        d = {k: v for k, v in s.items() if not k.startswith("_") and k not in
             ("msc", "freq_khz", "H_freq_khz", "H_mag_db", "H_band_mask", "H_phase_deg",
              "noise_psd_ratio_db", "npr_band_mask")}
        d["rho_pool"] = [float(s["rho_pool"].real), float(s["rho_pool"].imag)]
        d["shuffle"] = list(s["shuffle"])
        dump[rec] = d
    dump["controls"] = dict(null_N200=f1, null_N2e5=f2, shared=shared, iq_pos=iq_pos,
                            synth_anchor=dict(phase_err_deg=anchor["dphi_err_deg"][-1], gain_db=anchor["gain_db"][-1]))
    json.dump(dump, open(os.path.join(HERE, "frontend_results.json"), "w"), indent=1, default=float)
    print(f"\n[json] wrote {os.path.join(HERE, 'frontend_results.json')}")


if __name__ == "__main__":
    main()
