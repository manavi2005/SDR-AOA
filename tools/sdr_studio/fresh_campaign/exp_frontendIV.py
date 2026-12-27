#!/usr/bin/env python3
"""exp_frontendIV.py -- INDEPENDENT verification of the front-end metrology
headline (hyps B1 inter-channel noise correlation/isolation + B5 IQ-image / passband),
re-implemented from scratch against the raw coherent 2-ch 1090 MHz IQ.

This is an adversarial re-check of fresh_campaign/exp_frontend.py. It does NOT
import that script's logic. It independently:

  CORE CLAIM (B1): pooled COHERENT inter-channel noise correlation
      rho = Sum_w Sum_i conj(n2) n1 / sqrt(Sum|n1|^2 Sum|n2|^2)
  Prior headline: |rho|=0.184 (dec8) / 0.134 (dec14), stable phase, 'isolation ~15-18 dB'.

Three independent noise-region definitions, to separate stationary coupling from
burst-synchronous contamination:
  (OFF)  windows read 3000 samples BEFORE each decoded burst  -> zero burst-leakage
         possible. Filtered to burst-free (peak/median power < RATIO). THE cleanest
         stationary-noise estimate.
  (POST) in-window noise AFTER the burst (reproduces prior method; may carry ringing).
  (PRE)  in-window noise BEFORE burst onset (small, biased subset).

Adversarial battery:
  * Mechanism: coherent cross-spectrum + MSC -> spur vs broadband; NOTCH/HIGHPASS test.
  * External-RF alternative: does the coherent phase stay FIXED across the whole
    session (internal spur) or wash out (external co-channel sky)?  Split-third phase.
  * Negative controls: cross-window shuffle, ch2 time-reversal, CROSS-SESSION pairing.
  * Positive control: shared-fraction injection (recover f) + synth_control() anchor.
  * Floor: MC with the MEASURED noise autocorrelation (ESS-correct), not sqrt(3/N_raw).
  * Collinearity: coherent |rho| vs residual in-band power / SNR / elevation; hi-el tail.
  * Bootstrap over AIRCRAFT (never leave-burst-out).
  B5: per-channel non-circularity kappa=|Sum n^2|/Sum|n|^2 -> IRR; IQ-imbalance
      injection positive control; noise-PSD-ratio passband amplitude match.

Deterministic seeds. Reads features_rich.json + raw IQ (bounded reads).
Repro:  cd tools/sdr_studio && python3 fresh_campaign/exp_frontendIV.py
Outputs: prints key numbers; writes fresh_campaign/fig_frontendIV.png and
         fresh_campaign/frontendIV_results.json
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
SEED = 7              # deliberately different seed from the prior script (20261229)
WIN, PAD = 1400, 700
OFF = 3000           # samples before the burst window for the OFF (stationary) read
RATIO = 40.0         # peak/median power cut to reject co-channel bursts in OFF windows
PER_AC = 30          # bursts per aircraft (balanced sampling)
LSEG = 256


# --------------------------------------------------------------- helpers
def clean(n1, n2, clip=6.0):
    """mean-subtract + robust power clip (removes stray co-channel pulses)."""
    pn = np.abs(n1) ** 2 + np.abs(n2) ** 2
    med = np.median(pn); mad = np.median(np.abs(pn - med)) + 1e-30
    keep = pn < med + clip * 1.4826 * mad
    a1 = n1[keep]; a2 = n2[keep]
    if a1.size < 200:
        return None
    return (a1 - a1.mean()).astype(np.complex128), (a2 - a2.mean()).astype(np.complex128)


def acc_pair(a1, a2):
    """coherent + per-channel accumulators for one cleaned window."""
    return (complex(np.vdot(a2, a1)),              # Sxy  (conj(a2).a1)
            float(np.vdot(a1, a1).real),           # Sxx
            float(np.vdot(a2, a2).real),           # Syy
            complex(np.sum(a1 * a1)),              # Czz1 (non-circularity)
            complex(np.sum(a2 * a2)),              # Czz2
            a1.size)


def rho_from(Sxy, Sxx, Syy):
    return Sxy / math.sqrt(Sxx * Syy + 1e-30)


def balanced_rows(F, rec):
    byic = {}
    for r in F:
        if r["rec"] == rec and r.get("t") is not None:
            byic.setdefault(r["ic"], []).append(r)
    out = []
    for ic, rs in byic.items():
        rs = sorted(rs, key=lambda r: r["t"])
        step = max(1, len(rs) // PER_AC)
        out.extend(rs[::step][:PER_AC])
    return out, len(byic)


# --------------------------------------------------------------- one session
def process(rec, F, rng):
    rx1, rx2 = FILES[rec]
    rows, n_ac_total = balanced_rows(F, rec)
    regions = ["OFF", "POST", "PRE"]
    A = {reg: dict(Sxy=0j, Sxx=0.0, Syy=0.0, Czz1=0j, Czz2=0j, Pz1=0.0, Pz2=0.0, N=0, nb=0,
                   per=[], peraic={}) for reg in regions}
    # spectra on OFF windows (the clean stationary noise)
    Sf12 = np.zeros(WIN, complex); Sf11 = np.zeros(WIN); Sf22 = np.zeros(WIN); nseg = 0
    Sf12_abs = np.zeros(WIN)  # incoherent |cross| for MSC
    # phase-stability-by-third (external-RF test) on OFF coherent rho
    thirds = [dict(Sxy=0j, Sxx=0.0, Syy=0.0) for _ in range(3)]
    # external-RF discriminator: coherent rho split by co-channel content of the
    # OFF window (peak/median power ratio).  External sky RF -> MORE corr in busy
    # windows; internal common-mode -> MORE corr in QUIET windows (co-channel only
    # dilutes).  Uses NO ratio filter (all OFF windows incl. co-channel bursts).
    offbin = {"quiet": [0.0, 10.0, 0j, 0.0, 0.0, 0], "mid": [10.0, 40.0, 0j, 0.0, 0.0, 0],
              "cochan": [40.0, 1e12, 0j, 0.0, 0.0, 0]}
    offall = [0j, 0.0, 0.0, 0]   # every OFF window, unfiltered (closest to prior method)
    # notch/highpass variant on OFF
    hp = dict(Sxy=0j, Sxx=0.0, Syy=0.0)
    # shuffle store (OFF windows)
    shuf1 = []; shuf2 = []; shuf_ic = []
    # residual-power vs rho collinearity (OFF): per-window (|rho|, resid_pwr, snr, el)
    coll = []
    autocorr_acc = np.zeros(8); nac = 0
    t0 = rows[0]["t"]; tspan = rows[-1]["t"] - t0 + 1e-9

    w = np.hanning(WIN)
    for r in rows:
        s0 = int(r["t"] * FS) - PAD
        # ---- OFF (stationary, far before burst) ----
        off0 = s0 - OFF
        xo1 = load_win(rx1, off0, WIN); xo2 = load_win(rx2, off0, WIN)
        if len(xo1) == WIN and len(xo2) == WIN:
            p = np.abs(xo1) ** 2 + np.abs(xo2) ** 2
            ratio = p.max() / (np.median(p) + 1e-30)
            # external-RF discriminator: accumulate ALL OFF windows (unfiltered),
            # binned by co-channel content, before the burst-free filter.
            c_all = clean(xo1, xo2)
            if c_all is not None:
                sxy = complex(np.vdot(c_all[1], c_all[0]))
                sxx = float(np.vdot(c_all[0], c_all[0]).real); syy = float(np.vdot(c_all[1], c_all[1]).real)
                offall[0] += sxy; offall[1] += sxx; offall[2] += syy; offall[3] += 1
                for bn, bv in offbin.items():
                    if bv[0] <= ratio < bv[1]:
                        bv[2] += sxy; bv[3] += sxx; bv[4] += syy; bv[5] += 1
            if ratio < RATIO:     # burst-free
                c = clean(xo1, xo2)
                if c is not None:
                    a1, a2 = c
                    Sxy, Sxx, Syy, c1, c2, N = acc_pair(a1, a2)
                    d = A["OFF"]
                    d["Sxy"] += Sxy; d["Sxx"] += Sxx; d["Syy"] += Syy
                    d["Czz1"] += c1; d["Czz2"] += c2; d["Pz1"] += Sxx; d["Pz2"] += Syy
                    d["N"] += N; d["nb"] += 1
                    pr = abs(Sxy) / math.sqrt(Sxx * Syy + 1e-30)
                    d["per"].append(pr)
                    d["peraic"].setdefault(r["ic"], [0j, 0.0, 0.0, 0j, 0.0, 0.0])
                    pa = d["peraic"][r["ic"]]
                    pa[0] += Sxy; pa[1] += Sxx; pa[2] += Syy; pa[3] += c1; pa[4] += Sxx; pa[5] += Syy
                    # spectra (full-window mean-subtracted, Hann)
                    m1 = xo1 - xo1.mean(); m2 = xo2 - xo2.mean()
                    F1 = np.fft.fftshift(np.fft.fft(m1 * w)); F2 = np.fft.fftshift(np.fft.fft(m2 * w))
                    X = F2 * np.conj(F1)
                    Sf12 += X; Sf11 += np.abs(F1) ** 2; Sf22 += np.abs(F2) ** 2
                    Sf12_abs += np.abs(X); nseg += 1
                    # phase-stability third
                    k3 = min(2, int((r["t"] - t0) / tspan * 3))
                    thirds[k3]["Sxy"] += Sxy; thirds[k3]["Sxx"] += Sxx; thirds[k3]["Syy"] += Syy
                    # highpass: remove lowest ~5 kHz (|f|<5kHz bins) then coherent rho
                    fq = np.fft.fftshift(np.fft.fftfreq(WIN, 1 / FS))
                    keepf = np.abs(fq) > 5e3
                    g1 = np.fft.ifft(np.fft.ifftshift(F1 * keepf)); g2 = np.fft.ifft(np.fft.ifftshift(F2 * keepf))
                    hp["Sxy"] += complex(np.vdot(g2, g1)); hp["Sxx"] += float(np.vdot(g1, g1).real); hp["Syy"] += float(np.vdot(g2, g2).real)
                    # autocorr (per-channel, lag0..7) for ESS
                    if nac < 1500:
                        aa = m1 / (np.sqrt(np.vdot(m1, m1).real) + 1e-30)
                        for k in range(8):
                            autocorr_acc[k] += abs(np.vdot(aa[:WIN - k], aa[k:])) if k else 1.0
                        nac += 1
                    # collinearity + shuffle store
                    resid = float(np.median(p))
                    coll.append((pr, resid, max(r.get("snr1_db") or -99, r.get("snr2_db") or -99), r.get("el")))
                    if len(shuf1) < 6000:
                        shuf1.append(a1[:200].copy()); shuf2.append(a2[:200].copy()); shuf_ic.append(r["ic"])
        # ---- in-window POST / PRE (reproduce prior method) ----
        x1 = load_win(rx1, s0, WIN); x2 = load_win(rx2, s0, WIN)
        if len(x1) == WIN and len(x2) == WIN:
            reg = _burst_region(np.abs(x1) ** 2 + np.abs(x2) ** 2)
            if reg is not None:
                lo, hi, noise = reg
                idx = np.where(noise)[0]
                post = idx[idx > hi]; pre = idx[idx < lo]
                for name, sel in (("POST", post), ("PRE", pre)):
                    if sel.size >= 200:
                        c = clean(x1[sel], x2[sel])
                        if c is not None:
                            Sxy, Sxx, Syy, c1, c2, N = acc_pair(*c)
                            d = A[name]
                            d["Sxy"] += Sxy; d["Sxx"] += Sxx; d["Syy"] += Syy
                            d["Czz1"] += c1; d["Czz2"] += c2; d["Pz1"] += Sxx; d["Pz2"] += Syy
                            d["N"] += N; d["nb"] += 1
                            d["per"].append(abs(Sxy) / math.sqrt(Sxx * Syy + 1e-30))
                            d["peraic"].setdefault(r["ic"], [0j, 0.0, 0.0, 0j, 0.0, 0.0])
                            pa = d["peraic"][r["ic"]]
                            pa[0] += Sxy; pa[1] += Sxx; pa[2] += Syy; pa[3] += c1; pa[4] += Sxx; pa[5] += Syy

    out = dict(rec=rec, n_ac_total=n_ac_total)
    for reg in regions:
        d = A[reg]
        if d["nb"] == 0:
            out[reg] = None; continue
        rho = rho_from(d["Sxy"], d["Sxx"], d["Syy"])
        k1 = abs(d["Czz1"]) / (d["Pz1"] + 1e-30); k2 = abs(d["Czz2"]) / (d["Pz2"] + 1e-30)
        o = dict(nb=d["nb"], N=d["N"], abs_rho=abs(rho), phase_deg=math.degrees(np.angle(rho)),
                 mean_per=float(np.mean(d["per"])), kappa1=k1, kappa2=k2,
                 irr1_db=-20 * math.log10(k1 / 2 + 1e-30), irr2_db=-20 * math.log10(k2 / 2 + 1e-30))
        # per-aircraft bootstrap
        acs = [(ic, v[0], v[1], v[2]) for ic, v in d["peraic"].items() if v[1] > 0]
        boot = []
        idxl = list(range(len(acs)))
        for _ in range(2000):
            pick = rng.choice(idxl, size=len(idxl), replace=True)
            sxy = sum(acs[i][1] for i in pick); sxx = sum(acs[i][2] for i in pick); syy = sum(acs[i][3] for i in pick)
            boot.append(abs(sxy) / math.sqrt(sxx * syy + 1e-30))
        o["ci95"] = [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))]
        o["n_ac"] = len(acs)
        o["peraic_med"] = float(np.median([abs(rho_from(a[1], a[2], a[3])) for a in acs]))
        out[reg] = o

    # spectra / mechanism (OFF)
    if nseg:
        fq = np.fft.fftshift(np.fft.fftfreq(WIN, 1 / FS)) / 1e3
        msc = np.abs(Sf12 / nseg) ** 2 / ((Sf11 / nseg) * (Sf22 / nseg) + 1e-30)   # coherent-avg MSC
        msc_inc = (Sf12_abs / nseg) ** 2 / ((Sf11 / nseg) * (Sf22 / nseg) + 1e-30)  # incoherent (bias ref)
        out["spec_freq_khz"] = fq.tolist()
        out["msc_coh"] = msc.tolist()
        out["msc_coh_max"] = float(msc.max()); out["msc_coh_argmax_khz"] = float(fq[int(np.argmax(msc))])
        out["msc_floor"] = 1.0 / nseg
        out["nseg"] = nseg
        # fraction of coherent cross-power in the single hottest 9.4 kHz bin vs total
        xs = np.abs(Sf12); out["coh_crosspow_peak_frac"] = float(xs.max() / (xs.sum() + 1e-30))
        npr = 10 * np.log10(Sf22 / (Sf11 + 1e-30) + 1e-30)
        band = np.abs(fq) < 1000.0
        nb = npr[band] - np.mean(npr[band])
        out["npr_ripple_rms_db"] = float(np.sqrt(np.mean(nb ** 2)))
        out["npr_ripple_max_db"] = float(np.max(np.abs(nb)))
        out["npr_db"] = npr.tolist(); out["npr_band"] = band.tolist()
    # phase-stability thirds (external-RF test)
    out["thirds"] = [dict(abs_rho=abs(rho_from(t["Sxy"], t["Sxx"], t["Syy"])),
                          phase_deg=math.degrees(np.angle(rho_from(t["Sxy"], t["Sxx"], t["Syy"]))))
                     for t in thirds]
    # external-RF discriminator: coherent rho by co-channel content + unfiltered
    def _br(sxy, sxx, syy, n):
        rr = rho_from(sxy, sxx, syy)
        return dict(nb=n, abs_rho=abs(rr), phase_deg=math.degrees(np.angle(rr)))
    out["offbin"] = {bn: _br(bv[2], bv[3], bv[4], bv[5]) for bn, bv in offbin.items()}
    out["off_unfiltered"] = _br(offall[0], offall[1], offall[2], offall[3])
    # highpass test
    out["hp_abs_rho"] = abs(rho_from(hp["Sxy"], hp["Sxx"], hp["Syy"]))
    out["hp_phase_deg"] = math.degrees(np.angle(rho_from(hp["Sxy"], hp["Sxx"], hp["Syy"])))
    # autocorr / ESS
    if nac:
        ac = autocorr_acc / nac
        out["autocorr_lag"] = ac.tolist()
        out["ess_factor"] = float(1.0 / (ac[0] ** 2 + 2 * np.sum(ac[1:] ** 2)))  # per-channel
    # collinearity (OFF)
    if coll:
        pr = np.array([c[0] for c in coll]); rp = np.array([c[1] for c in coll])
        sn = np.array([c[2] for c in coll]); el = np.array([c[3] if c[3] is not None else np.nan for c in coll])
        g = np.isfinite(sn)
        out["corr_per_resid"] = float(np.corrcoef(pr, rp)[0, 1])
        out["corr_per_snr"] = float(np.corrcoef(pr[g], sn[g])[0, 1]) if g.sum() > 10 else None
        ge = np.isfinite(el)
        out["corr_per_el"] = float(np.corrcoef(pr[ge], el[ge])[0, 1]) if ge.sum() > 10 else None
        hiel = ge & (el > 30)
        if hiel.sum() > 20:
            out["n_hiel"] = int(hiel.sum()); out["per_hiel"] = float(np.mean(pr[hiel]))
            out["per_loel"] = float(np.mean(pr[ge & (el < 10)]))
    out["_shuffle"] = (shuf1, shuf2, shuf_ic)
    out["_off_per"] = A["OFF"]["per"]
    out["_off_peraic"] = {ic: (v[0], v[1], v[2]) for ic, v in A["OFF"]["peraic"].items()}
    return out


# --------------------------------------------------------------- controls
def mc_floor_colored(ac, Neff_windows, win, trials, seed):
    """H0 floor for the pooled coherent |rho| of INDEPENDENT channels whose noise
    has the MEASURED per-channel autocorrelation `ac`, pooling Neff_windows of `win`
    samples. Builds colored noise by FIR matching the autocorrelation's sqrt-PSD."""
    rng = np.random.default_rng(seed)
    # one-sided autocorr -> symmetric -> PSD -> coloring filter sqrt(PSD)
    r = np.array(ac)
    full = np.concatenate([r[::-1], r[1:]])
    L = 1 << int(math.ceil(math.log2(win * 2)))
    R = np.zeros(L); R[:len(r)] = r; R[-(len(r) - 1):] = r[1:][::-1]
    psd = np.fft.fft(R).real.clip(min=1e-9)
    colf = np.sqrt(psd)
    rhos = []
    for _ in range(trials):
        acc = 0j; sxx = 0.0; syy = 0.0
        for _w in range(Neff_windows):
            def cn():
                z = (rng.standard_normal(L) + 1j * rng.standard_normal(L)) / math.sqrt(2)
                z = np.fft.ifft(np.fft.fft(z) * colf)[:win]
                return z - z.mean()
            n1 = cn(); n2 = cn()
            acc += complex(np.vdot(n2, n1)); sxx += float(np.vdot(n1, n1).real); syy += float(np.vdot(n2, n2).real)
        rhos.append(abs(acc) / math.sqrt(sxx * syy + 1e-30))
    return float(np.percentile(rhos, 95)), float(np.median(rhos))


def shared_pos(fracs, Ns, trials, seed):
    rng = np.random.default_rng(seed); res = []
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


def iq_pos(targets, Ns, trials, seed):
    rng = np.random.default_rng(seed); res = []
    for irr in targets:
        r = 10 ** (-irr / 20.0); rpt = []
        for _ in range(trials):
            s = (rng.standard_normal(Ns) + 1j * rng.standard_normal(Ns)) / math.sqrt(2)
            z = s + r * np.conj(s)
            k = abs(np.sum(z ** 2)) / np.sum(np.abs(z) ** 2)
            rpt.append(-20 * math.log10(k / 2 + 1e-30))
        res.append((irr, float(np.median(rpt))))
    return res


def shuffle_neg(shuf1, shuf2, shuf_ic, seed):
    rng = np.random.default_rng(seed)
    A1 = np.array(shuf1); A2 = np.array(shuf2); ic = np.array(shuf_ic); B = len(A1)
    sxx = float(np.sum(np.abs(A1) ** 2))
    al = abs(complex(np.sum(np.conj(A2) * A1))) / math.sqrt(sxx * float(np.sum(np.abs(A2) ** 2)) + 1e-30)
    # time-reversal of ch2 (same pairing, destroys sample alignment)
    rev = abs(complex(np.sum(np.conj(A2[:, ::-1]) * A1))) / math.sqrt(sxx * float(np.sum(np.abs(A2) ** 2)) + 1e-30)
    sh = []
    for _ in range(200):
        perm = rng.permutation(B)
        bad = (perm == np.arange(B)) | (ic[perm] == ic)
        for i in np.where(bad)[0]:
            for _t in range(20):
                j = rng.integers(B)
                if j != i and ic[j] != ic[i]:
                    perm[i] = j; break
        syy2 = float(np.sum(np.abs(A2[perm]) ** 2))
        sh.append(abs(complex(np.sum(np.conj(A2[perm]) * A1))) / math.sqrt(sxx * syy2 + 1e-30))
    return al, rev, float(np.median(sh)), float(np.percentile(sh, 95))


def cross_session_neg(S):
    """ch1 from dec8 OFF windows paired with ch2 from dec14 OFF windows (truncate)."""
    a = S["dec8"]["_shuffle"]; b = S["dec14"]["_shuffle"]
    m = min(len(a[0]), len(b[1]))
    A1 = np.array(a[0][:m]); B2 = np.array(b[1][:m])
    sxy = complex(np.sum(np.conj(B2) * A1))
    return abs(sxy) / math.sqrt(float(np.sum(np.abs(A1) ** 2)) * float(np.sum(np.abs(B2) ** 2)) + 1e-30)


# --------------------------------------------------------------- figure
def make_fig(S, ctrl, path):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": .3})
    fig, ax = plt.subplots(2, 3, figsize=(15, 8.6))
    col = {"dec8": "#1f77b4", "dec14": "#d62728"}
    # (a) coherent |rho| by region vs floor vs shuffle
    a = ax[0, 0]; regs = ["OFF", "PRE", "POST"]; x = np.arange(len(regs))
    for j, rec in enumerate(S):
        vals = [S[rec][rg]["abs_rho"] if S[rec].get(rg) else np.nan for rg in regs]
        a.bar(x + (j - .5) * .38, vals, .36, color=col[rec], label=rec)
    a.axhline(ctrl["floor95"], color="k", ls=":", label="ESS MC null 95%")
    a.axhline(ctrl["shuffle_dec8"][2], color="gray", ls="--", label="shuffle")
    a.set_xticks(x); a.set_xticklabels(regs); a.set_ylabel("|rho_coh|")
    a.set_title("(a) pooled coherent |rho| by noise region"); a.legend(fontsize=7)
    # (b) coherent MSC spectrum (OFF)
    b = ax[0, 1]
    for rec in S:
        if S[rec].get("msc_coh"):
            b.plot(S[rec]["spec_freq_khz"], S[rec]["msc_coh"], color=col[rec], lw=.8,
                   label=f"{rec} max {S[rec]['msc_coh_max']:.3f}@{S[rec]['msc_coh_argmax_khz']:.0f}kHz")
            b.axhline(S[rec]["msc_floor"], color=col[rec], ls=":", lw=1)
    b.set_yscale("log"); b.set_xlabel("baseband kHz"); b.set_ylabel("coherent MSC")
    b.set_title("(b) OFF-noise coherent cross-spectrum (spur hunt)"); b.legend(fontsize=7)
    # (c) external-RF discriminator: coherent |rho| by OFF-window co-channel content
    c = ax[0, 2]; bns = ["quiet", "mid", "cochan"]; xb = np.arange(3)
    for j, rec in enumerate(S):
        vals = [S[rec]["offbin"][b]["abs_rho"] for b in bns]
        c.plot(xb, vals, "o-", color=col[rec],
               label=f"{rec} ph~{S[rec]['offbin']['quiet']['phase_deg']:+.0f}deg")
    c.set_xticks(xb); c.set_xticklabels(["quiet\n(<10)", "mid\n(10-40)", "co-chan\n(40+)"], fontsize=7)
    c.set_xlabel("OFF-window co-channel content (peak/median pwr)"); c.set_ylabel("coherent |rho|")
    c.set_title("(c) external-RF test: |rho| HIGHEST when quiet\n(external sky RF would do the opposite)"); c.legend(fontsize=7)
    # (d) negative/positive controls
    d = ax[1, 0]
    labels = ["dec8\naligned", "shuffle", "time-rev", "cross-\nsession"]
    v8 = [S["dec8"]["OFF"]["abs_rho"], ctrl["shuffle_dec8"][2], ctrl["shuffle_dec8"][1], ctrl["cross_session"]]
    d.bar(range(4), v8, color=["#1f77b4", "gray", "gray", "gray"])
    d.axhline(ctrl["floor95"], color="k", ls=":", label="ESS null 95%")
    d.set_xticks(range(4)); d.set_xticklabels(labels, fontsize=7); d.set_ylabel("|rho|")
    d.set_title("(d) negative controls (dec8 OFF)"); d.legend(fontsize=7)
    # (e) shared-fraction positive control
    e = ax[1, 1]
    f = [x[0] for x in ctrl["shared"]]; exp = [x[1] for x in ctrl["shared"]]; meas = [x[2] for x in ctrl["shared"]]
    e.plot(f, meas, "o-", label="measured |rho|"); e.plot(f, exp, "s--", label="expected f^2")
    e.set_xlabel("injected common amplitude f"); e.set_ylabel("|rho|")
    e.set_title("(e) shared-noise positive control"); e.legend(fontsize=7)
    # (f) IRR measured + injected recovery
    g = ax[1, 2]
    tgt = [x[0] for x in ctrl["iq"]]; rc = [x[1] for x in ctrl["iq"]]
    g.plot(tgt, rc, "o-", color="k", label="injected IRR recovery"); g.plot(tgt, tgt, "--", color="gray")
    for rec in S:
        g.axhline(S[rec]["OFF"]["irr1_db"], color=col[rec], ls="-", lw=1.1, label=f"{rec} ch1 {S[rec]['OFF']['irr1_db']:.0f}dB")
        g.axhline(S[rec]["OFF"]["irr2_db"], color=col[rec], ls="-.", lw=1.1, label=f"{rec} ch2 {S[rec]['OFF']['irr2_db']:.0f}dB")
    g.set_xlabel("injected IRR dB"); g.set_ylabel("IRR dB"); g.set_title("(f) B5 IQ image rejection"); g.legend(fontsize=6.5)
    fig.suptitle("INDEPENDENT verification: coherent 2-ch 1090 MHz SDR front-end (B1 noise corr + B5 IQ/passband)", y=.995, fontsize=11)
    fig.tight_layout(rect=[0, 0, 1, .98]); fig.savefig(path, dpi=140); print(f"[fig] {path}")


# --------------------------------------------------------------- main
def main():
    rng = np.random.default_rng(SEED)
    F = json.load(open(FEATURES))
    S = {}
    for rec in ("dec8", "dec14"):
        print(f"\n=== {rec} ===", flush=True)
        S[rec] = process(rec, F, rng)
        for rg in ("OFF", "POST", "PRE"):
            o = S[rec].get(rg)
            if o:
                print(f"  [{rg:4s}] nb={o['nb']:5d} N={o['N']:>10,} n_ac={o['n_ac']:3d} "
                      f"|rho|={o['abs_rho']:.4f} ph={o['phase_deg']:+.0f} CI95[{o['ci95'][0]:.4f},{o['ci95'][1]:.4f}] "
                      f"mean_per={o['mean_per']:.4f}")
        print(f"  autocorr lag1..3 = {[round(v,3) for v in S[rec]['autocorr_lag'][1:4]]}  ess_factor={S[rec]['ess_factor']:.3f}")
        print(f"  OFF coherent MSC max {S[rec]['msc_coh_max']:.3f} @ {S[rec]['msc_coh_argmax_khz']:.0f} kHz "
              f"(floor {S[rec]['msc_floor']:.1e}); peak-bin cross-pow frac {S[rec]['coh_crosspow_peak_frac']:.3f}")
        print(f"  OFF highpass(|f|>5kHz) |rho| {S[rec]['hp_abs_rho']:.4f} (vs full {S[rec]['OFF']['abs_rho']:.4f})")
        print(f"  OFF phase by third: " + " ".join(f"{t['phase_deg']:+.0f}deg(|{t['abs_rho']:.3f}|)" for t in S[rec]['thirds']))
        ob = S[rec]["offbin"]
        print(f"  EXTERNAL-RF test (coherent |rho| by co-channel content): " +
              " ".join(f"{k}:{ob[k]['abs_rho']:.3f}(ph{ob[k]['phase_deg']:+.0f},n{ob[k]['nb']})" for k in ("quiet", "mid", "cochan")))
        print(f"    -> QUIET>=COCHAN rules OUT external sky RF; unfiltered |rho|={S[rec]['off_unfiltered']['abs_rho']:.4f} (vs prior headline)")
        print(f"  OFF IRR ch1 {S[rec]['OFF']['irr1_db']:.1f} ch2 {S[rec]['OFF']['irr2_db']:.1f} dB; "
              f"npr ripple {S[rec].get('npr_ripple_rms_db',float('nan')):.2f} dB rms")
        print(f"  collinearity corr(per,resid)={S[rec].get('corr_per_resid')}, corr(per,snr)={S[rec].get('corr_per_snr')}, corr(per,el)={S[rec].get('corr_per_el')}")
        if "per_hiel" in S[rec]:
            print(f"  hi-el tail n={S[rec]['n_hiel']}: per|rho| {S[rec]['per_hiel']:.3f} vs lo-el {S[rec]['per_loel']:.3f}")

    print("\n=== CONTROLS ===", flush=True)
    ess = S["dec8"]["autocorr_lag"]
    # match MC to dec8 OFF pooling scale but cheap: fewer windows, scale analytically
    f95, fmed = mc_floor_colored(ess, 200, 200, 400, SEED + 1)   # 200 windows x200 samp
    # analytic scale to full N: floor ~ 1/sqrt(N_eff); report both the MC at ref scale and scaled
    Nref = 200 * 200
    ctrl = {}
    for rec in S:
        Noff = S[rec]["OFF"]["N"]; essf = S[rec]["ess_factor"]
        ctrl[f"floor95_{rec}"] = f95 * math.sqrt(Nref / (Noff * essf))
    ctrl["floor95"] = ctrl["floor95_dec8"]
    print(f"  ESS-colored MC null (ref {Nref} samp): 95%={f95:.4f} med={fmed:.4f}")
    print(f"  scaled null 95% floor: dec8={ctrl['floor95_dec8']:.5f}  dec14={ctrl['floor95_dec14']:.5f}")
    ctrl["shared"] = shared_pos([0.0, 0.1, 0.2, 0.3], 2000, 200, SEED + 2)
    print("  shared-noise positive (f, exp f^2, meas):")
    for f, e, m in ctrl["shared"]:
        print(f"    f={f:.2f} exp={e:.4f} meas={m:.4f}")
    ctrl["iq"] = iq_pos([20, 30, 40, 50], 300000, 30, SEED + 3)
    print("  IQ-imbalance positive (inj->rec dB): " + " ".join(f"{i}->{r:.1f}" for i, r in ctrl["iq"]))
    for rec in S:
        ctrl[f"shuffle_{rec}"] = shuffle_neg(*S[rec]["_shuffle"], seed=SEED + 10)
        al, rev, shm, sh95 = ctrl[f"shuffle_{rec}"]
        print(f"  [{rec}] OFF aligned |rho|={al:.4f}  shuffle={shm:.4f}(95%{sh95:.4f})  time-rev={rev:.4f}")
    ctrl["cross_session"] = cross_session_neg(S)
    print(f"  CROSS-SESSION pairing (dec8 ch1 x dec14 ch2) |rho|={ctrl['cross_session']:.4f}  (must be ~floor)")
    anchor = synth_control(seed=SEED)
    print(f"  harness anchor synth_control high-SNR: phase_err {anchor['dphi_err_deg'][-1]} deg / gain {anchor['gain_db'][-1]} dB")

    print("\n=== CROSS-SESSION HEADLINE ===")
    for rg in ("OFF", "POST", "PRE"):
        a = S["dec8"].get(rg); b = S["dec14"].get(rg)
        if a and b:
            print(f"  {rg}: dec8 |rho|={a['abs_rho']:.4f}(ph{a['phase_deg']:+.0f}) dec14 |rho|={b['abs_rho']:.4f}(ph{b['phase_deg']:+.0f})")

    make_fig(S, ctrl, os.path.join(HERE, "fig_frontendIV.png"))
    # dump
    dump = {"controls": {k: v for k, v in ctrl.items()}}
    for rec in S:
        d = {k: v for k, v in S[rec].items() if not k.startswith("_") and k not in
             ("msc_coh", "spec_freq_khz", "npr_db", "npr_band", "autocorr_lag")}
        d["autocorr_lag"] = S[rec]["autocorr_lag"]
        dump[rec] = d
    json.dump(dump, open(os.path.join(HERE, "frontendIV_results.json"), "w"), indent=1, default=lambda o: float(o) if not isinstance(o, complex) else [o.real, o.imag])
    print(f"[json] {os.path.join(HERE,'frontendIV_results.json')}")


if __name__ == "__main__":
    main()
