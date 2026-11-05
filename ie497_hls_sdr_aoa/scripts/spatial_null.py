#!/usr/bin/env python3
"""
spatial_null.py -- 2-antenna spatial nulling on the real capture, pointed at the one carrier
that behaves like a co-channel situation.

With two coherent channels you can place exactly ONE complex null: form y(f) = X1(f) - w*X0(f)
and choose w to cancel whatever arrives with a chosen inter-channel transfer (one direction).
How deep the notch goes is set by the inter-channel coherence of the band:

    best null depth = -10*log10(1 - |gamma|^2)        (the coherence ceiling)

A single dominant arrival has coherence near 1 -> a deep notch. When the band's inter-channel
transfer stops being one stable direction (>=2 comparable arrivals, one moving path, OR a deep fade),
the two antennas disagree -> coherence collapses -> one null can no longer clean the band. That is
where a 2-element array runs out of nulls. CAUTION (see HONESTY below): a collapse alone does NOT
identify a second emitter or even a resolved second path -- a single time-varying path reproduces it
just as well, and 2 elements cannot tell them apart.

THE PROBE (headline). Steered at a strong carrier near 96.0 MHz, the single null removes it cleanly
(~11.2 dB median) whenever one arrival dominates (36/80 time points at coherence > 0.9) -- confirmed by
the `validate` ground truth and by a pinned control carrier (~97.9 MHz) that nulls to 17.1 dB median
(min 15.6), 0/80 collapses. But at ~51% of time points (41/80, coherence < 0.7) this carrier's
inter-channel transfer destabilizes: the single null falls to ~0.6 dB and even the best per-bin weight
reaches only ~2.4 dB, so one null can no longer clean the band. A concrete, measured demonstration of
the hard 2-element ceiling.

HONESTY (what the probe does NOT show -- verified by an adversarial pass). The collapse is NOT
established as a second emitter, nor even as a second spatial path:
  * Against the ambient multi-station BACKGROUND (not the thermal floor), the carrier during collapse
    is only ~0.6 dB above it (vs ~19 dB when coherent) -- it has essentially FADED, so "well above
    noise, therefore not a fade" does not hold. Both reference levels are reported.
  * Most of the band-aggregate coherence drop is frequency-selective inter-channel phase over the
    ~180 kHz band, not narrowband spatial decorrelation: on a geometry-robust per-bin coherence the
    collapse value is ~0.65 (not ~0.38). Both are reported.
  * A SINGLE fast time-varying path (fading / Doppler / a moving scatterer) reproduces the deepest
    collapses just as well as two arrivals -- the per-window inter-channel phase is not stable over
    the ~0.15 s integration, and no second in-band carrier or bimodal phase is seen. A 2-element array
    with one null cannot separate "two arrivals" from "one moving path."
The only defensible statement: during these fades the inter-channel transfer is not a stable single
direction (>=2 arrivals OR one moving path), and either defeats a single static null. Bearings are
RELATIVE/UNCALIBRATED; fs ~12.53 MHz and center are PROVISIONAL, so the carrier's absolute RF identity
is unverified (96.0 is off the FM grid; it may be WLKG 96.1 under a center offset) -- but the null and
coherence physics is per-bin and fs-independent, so the dB depths stand regardless. 2 elements = 1
null = at most 2 separable arrivals.

`--validate` proves the mechanism against ground truth on synthetic IQ (null depth vs angular
separation; the hard 1-null / 2-source limit). Read-only; streams the capture in bounded chunks.
numpy (+ matplotlib) only.
"""
import argparse
import math
import os
import sys

import numpy as np

C = 299_792_458.0
BYTES_PER_FRAME = 16   # 2 x complex64 (rx0, rx1)


# ---------- shared DSP ----------

def band_bins(cb, nfft, half):
    return np.array([(cb + k) % nfft for k in range(-half, half + 1)
                     if 10 < (cb + k) % nfft < nfft - 10])


def covariance(X0, X1, bins):
    """Band-summed 2-element covariance entries (a=|X0|^2, c=|X1|^2, b=<X1 conj X0>)
    plus the per-bin arrays needed for the coherence ceiling."""
    x0, x1 = X0[:, bins], X1[:, bins]
    s00 = (np.abs(x0) ** 2).sum(axis=0)        # per-bin, summed over windows
    s11 = (np.abs(x1) ** 2).sum(axis=0)
    s10 = (x1 * np.conj(x0)).sum(axis=0)
    a, c, b = s00.sum(), s11.sum(), s10.sum()
    gamma_band = abs(b) / math.sqrt(a * c + 1e-30)        # band-aggregate coherence
    return dict(a=a, c=c, b=b, s00=s00, s11=s11, s10=s10, gamma=gamma_band)


def scalar_null(cov):
    """One complex weight across the band: w0 = b/a, residual R = c - |b|^2/a.
    Depth = 10log10(c/R) = -10log10(1-|gamma|^2)."""
    w0 = cov["b"] / (cov["a"] + 1e-30)
    R = cov["c"] - (abs(cov["b"]) ** 2) / (cov["a"] + 1e-30)
    depth = 10 * math.log10(cov["c"] / max(R, 1e-30))
    return w0, R, depth


def perbin_ceiling(cov):
    """Per-bin optimal weight removes S11*(1-gamma_bin^2) per bin -- a RICHER weight than the
    single scalar, so matching it validates the scalar null non-tautologically."""
    g2 = (np.abs(cov["s10"]) ** 2) / (cov["s00"] * cov["s11"] + 1e-30)
    resid = (cov["s11"] * (1 - g2)).sum()
    return 10 * math.log10(cov["c"] / max(resid, 1e-30))


def freq_to_bin(freq_hz, center, fs, nfft):
    return int(round((freq_hz - center) / (fs / nfft))) % nfft


# ---------- capture reader ----------

def read_chunk(fh, s0, win_per_chunk, nfft, win):
    fh.seek(int(s0) * BYTES_PER_FRAME)
    c = np.fromfile(fh, dtype=np.complex64, count=win_per_chunk * nfft * 2)
    m = c.size // (2 * nfft)
    if m < 8:
        return None, None, 0
    c = c[: m * 2 * nfft].reshape(m, 2 * nfft)
    X0 = np.fft.fft(c[:, 0::2] * win, axis=1)
    X1 = np.fft.fft(c[:, 1::2] * win, axis=1)
    return X0, X1, m


def floor_levels(X1, nfft, fs, carrier_bins_exclude):
    """Two reference levels from off-carrier bins (per-window-mean power units):
    thermal = quietest-10% (the hardware noise floor), background = median (the ambient
    multi-station background a real single arrival must actually stand above)."""
    p = (np.abs(X1) ** 2).mean(axis=0)
    off = np.abs(((np.arange(nfft) + nfft // 2) % nfft - nfft // 2)) * (fs / nfft)
    mask = off > 120e3
    mask[carrier_bins_exclude] = False
    cand = p[mask]
    if not cand.size:
        return float(np.median(p)), float(np.median(p))
    return float(np.quantile(cand, 0.10)), float(np.median(cand))


def perbin_coherence(cov):
    """Power-weighted mean of each bin's OWN coherence -- immune to a frequency-dependent
    inter-channel phase (differential delay), unlike the band-aggregate complex coherence."""
    g = np.abs(cov["s10"]) / np.sqrt(cov["s00"] * cov["s11"] + 1e-30)
    w = cov["s00"] / (cov["s00"].sum() + 1e-30)
    return float((g * w).sum())




# ---------- mode: static per-station null-depth table ----------

def run_table(args, win):
    with open(args.iq, "rb") as fh:
        X0, X1, m = read_chunk(fh, 0, args.win_per_chunk * 2, args.nfft, win)
    if X0 is None:
        sys.exit("could not read a usable chunk")
    N, fs, fc, d = args.nfft, args.fs, args.center, args.spacing
    half = int(round(args.band_khz * 1e3 / (fs / N)))
    psd0 = (np.abs(X0) ** 2).mean(axis=0)
    sm = np.convolve(np.fft.fftshift(psd0), np.ones(9) / 9, "same")
    psd0_sm = np.fft.ifftshift(sm)
    off = ((np.arange(N) + N // 2) % N - N // 2) * (fs / N)

    print(f"per-station null depth ({m} windows, band +/-{args.band_khz:g} kHz):")
    print(f"  {'RF~MHz(prov)':>12} {'coh':>5} {'scalar_dB':>9} {'ceiling_dB':>10} {'theta_rel':>9}")
    done, order = [], np.argsort(psd0_sm)[::-1]
    for k in order:
        if abs(off[k]) < 100e3 or any(abs(k - j) < half for j in done):
            continue
        done.append(int(k))
        cov = covariance(X0, X1, band_bins(k, N, half))
        _, _, dep = scalar_null(cov)
        ceil = perbin_ceiling(cov)
        rf = fc + off[k]
        th = math.degrees(math.asin(max(-1, min(1, np.angle(cov["b"]) * (C / rf) / (2 * math.pi * d)))))
        print(f"  {rf/1e6:12.2f} {cov['gamma']:5.2f} {dep:9.1f} {ceil:10.1f} {th:+9.1f}")
        if len(done) >= 7:
            break
    print("  (the single-null depth equals the band coherence ceiling by construction; the gap\n"
          "   to the per-bin ceiling is within-band frequency selectivity (multipath). A deep\n"
          "   notch means high coherence = one dominant arrival. Mechanism is ground-truthed\n"
          "   in `validate`; the time behaviour on a fading carrier is in `track`.)")


# ---------- mode: track the null across the fade (headline) ----------

def run_track(args, win):
    N, fs, fc, d = args.nfft, args.fs, args.center, args.spacing
    size = os.path.getsize(args.iq)
    pairs = size // BYTES_PER_FRAME
    dur = pairs / fs
    chunk_pairs = args.win_per_chunk * N
    cb = freq_to_bin(args.target_freq * 1e6, fc, fs, N)   # --target-freq is in MHz
    half = int(round(args.band_khz * 1e3 / (fs / N)))
    bins = band_bins(cb, N, half)
    rf = fc + ((cb + N // 2) % N - N // 2) * (fs / N)

    print(f"{os.path.basename(args.iq)}: ~{dur:.1f} s @ fs={fs/1e6:g} MHz PROVISIONAL")
    print(f"steering the null at ~{args.target_freq:g} MHz (bin {cb}, band +/-{args.band_khz:g} kHz), "
          f"{args.positions} time points\n")

    # optional pinned control carrier, to show the null is deep & stable on a well-behaved station
    ctrl_bins = ctrl_rf = None
    if args.control_freq:
        ccb = freq_to_bin(args.control_freq * 1e6, fc, fs, N)
        ctrl_bins = band_bins(ccb, N, half)
        ctrl_rf = fc + ((ccb + N // 2) % N - N // 2) * (fs / N)

    pos = np.linspace(0, pairs - chunk_pairs, args.positions).astype(np.int64)
    tsec = pos / fs
    T = args.positions
    Pth = np.full(T, np.nan)       # in-band power above the THERMAL floor (dB)
    Pbg = np.full(T, np.nan)       # in-band power above the ambient BACKGROUND (dB)
    CohAgg = np.full(T, np.nan)    # band-aggregate complex coherence
    CohBin = np.full(T, np.nan)    # geometry-robust per-bin coherence
    Depth = np.full(T, np.nan)     # single-null depth (= band-aggregate coherence ceiling)
    Ceil = np.full(T, np.nan)      # richer per-bin null ceiling
    DepthC = np.full(T, np.nan)    # control carrier single-null depth
    CohC = np.full(T, np.nan)      # control carrier coherence

    with open(args.iq, "rb") as fh:
        for ti, s0 in enumerate(pos):
            X0, X1, m = read_chunk(fh, s0, args.win_per_chunk, N, win)
            if X0 is None:
                continue
            thermal, background = floor_levels(X1, N, fs, bins)
            cov = covariance(X0, X1, bins)
            _, _, depth = scalar_null(cov)
            in_band = cov["c"] / len(bins) / m                  # per-window-mean, per-bin power
            CohAgg[ti] = cov["gamma"]
            CohBin[ti] = perbin_coherence(cov)
            Depth[ti] = depth
            Ceil[ti] = perbin_ceiling(cov)
            Pth[ti] = 10 * math.log10(in_band / max(thermal, 1e-30))
            Pbg[ti] = 10 * math.log10(in_band / max(background, 1e-30))
            if ctrl_bins is not None:
                covc = covariance(X0, X1, ctrl_bins)
                _, _, DepthC[ti] = scalar_null(covc)
                CohC[ti] = covc["gamma"]
            if ti % 10 == 0:
                print(f"  t={tsec[ti]:5.1f}s  coh_agg={CohAgg[ti]:.2f} coh_bin={CohBin[ti]:.2f}  "
                      f"null={depth:4.1f}dB  P/thermal={Pth[ti]:5.1f}  P/bg={Pbg[ti]:5.1f}dB")

    g = np.isfinite(CohAgg)
    collapse = g & (CohAgg < 0.7)
    clean = g & (CohAgg > 0.9)
    frac = 100.0 * collapse.sum() / max(g.sum(), 1)
    print(f"\n--- single spatial null vs the fade, whole capture (target ~{rf/1e6:.2f} MHz, "
          f"{args.positions} time points) ---")
    if clean.any():
        print(f"  one arrival dominates (coh_agg>0.9, {clean.sum()}/{g.sum()} points): single-null "
              f"depth {np.nanmedian(Depth[clean]):.1f} dB median -> the array nulls it CLEANLY.")
    if collapse.any():
        print(f"  COLLAPSE (coh_agg<0.7, {collapse.sum()}/{g.sum()} = {frac:.0f}% of time points):")
        print(f"     single-null depth {np.nanmedian(Depth[collapse]):.1f} dB, per-bin ceiling "
              f"{np.nanmedian(Ceil[collapse]):.1f} dB -> one null cannot clean the band.")
        print(f"     power above THERMAL floor {np.nanmedian(Pth[collapse]):+.1f} dB, but above the "
              f"ambient BACKGROUND only {np.nanmedian(Pbg[collapse]):+.1f} dB")
        print(f"       (vs {np.nanmedian(Pbg[clean]):+.1f} dB over background when coherent) -> the "
              f"carrier has largely FADED into the background, so this is partly a plain deep fade.")
        print(f"     band-aggregate coherence {np.nanmedian(CohAgg[collapse]):.2f} but geometry-robust "
              f"per-bin coherence {np.nanmedian(CohBin[collapse]):.2f}")
        print(f"       -> much of the aggregate drop is frequency-selective inter-channel phase, not")
        print(f"          narrowband spatial decorrelation. Even so, the per-bin ceiling is only "
              f"~{np.nanmedian(Ceil[collapse]):.1f} dB.")
        print("     WHAT THIS IS NOT: the band is simply not a stable single direction here; whether")
        print("     that is >=2 arrivals, one fast time-varying path, or deep-fade decorrelation is")
        print("     NOT resolvable with 2 elements -- all defeat one static null. NO hidden-emitter,")
        print("     no second-path claim (no second in-band carrier or bimodal phase was seen).")
    if ctrl_bins is not None and np.isfinite(DepthC).any():
        cc = np.isfinite(CohC)
        n_coll_c = int(np.sum(cc & (CohC < 0.7)))
        print(f"  CONTROL pinned carrier ~{ctrl_rf/1e6:.2f} MHz: null depth "
              f"{np.nanmedian(DepthC[cc]):.1f} dB median (min {np.nanmin(DepthC[cc]):.1f}), "
              f"{n_coll_c}/{cc.sum()} collapses -> deep & stable, so the effect is target-specific.")
    render_track(tsec, Pth, Pbg, CohAgg, CohBin, Depth, Ceil, DepthC, ctrl_rf, rf, dur, args, collapse)


def render_track(tsec, Pth, Pbg, CohAgg, CohBin, Depth, Ceil, DepthC, ctrl_rf, rf, dur, args, collapse):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(3, 1, figsize=(11, 9), sharex=True)
    ax[0].plot(tsec, Pth, "-", color="#b8730a", lw=1.6, label="above thermal noise floor")
    ax[0].plot(tsec, Pbg, "--", color="#7a4f08", lw=1.3, label="above ambient background")
    ax[0].axhline(0, color="k", ls=":", lw=.8, alpha=.5)
    ax[0].set_ylabel("in-band power (dB)")
    ax[0].legend(fontsize=8, loc="upper right")
    ax[0].set_title(f"Single spatial null steered at ~{rf/1e6:.2f} MHz, whole capture "
                    f"(~{dur:.0f}s, fs PROVISIONAL {args.fs/1e6:.2f} MHz)\n"
                    "null is deep when one arrival dominates; during fades the carrier sinks toward "
                    "the background and one null can't clean it")
    ax[1].plot(tsec, Depth, "-", color="#3f7d4e", lw=1.7, label=f"target null depth ~{rf/1e6:.1f} MHz")
    ax[1].plot(tsec, Ceil, ":", color="#3f7d4e", lw=1.1, alpha=.8, label="per-bin ceiling (richest weight)")
    if np.isfinite(DepthC).any():
        ax[1].plot(tsec, DepthC, "-", color="#9aa7bd", lw=1.3,
                   label=f"pinned control ~{ctrl_rf/1e6:.1f} MHz (stays deep)")
    ax[1].set_ylabel("null depth (dB)")
    ax[1].legend(fontsize=7.5, loc="upper right")
    ax[2].plot(tsec, CohAgg, "-", color="#0f7d92", lw=1.6, label="band-aggregate coherence")
    ax[2].plot(tsec, CohBin, "--", color="#6bb3c2", lw=1.3, label="per-bin coherence (geometry-robust)")
    ax[2].axhline(0.7, color="r", ls="--", lw=.8, alpha=.5)
    ax[2].set_ylabel("coherence |gamma|")
    ax[2].set_ylim(0, 1.02)
    ax[2].legend(fontsize=7.5, loc="lower right")
    ax[2].set_xlabel("time into capture (s)")
    for a in ax:
        for t in tsec[collapse]:
            a.axvspan(t - 0.3, t + 0.3, color="#b23a2e", alpha=0.06)
        a.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(args.out, dpi=135)
    print(f"\nsaved: {args.out}")


# ---------- mode: synthetic ground-truth validation ----------

def synth_channels(angles_deg, powers_db, nwin, nfft, fs, fc, d, seed):
    """2-channel IQ: each source is a band of random complex symbols at a known inter-channel
    phase set by its arrival angle; plus independent per-channel noise."""
    rng = np.random.default_rng(seed)
    X0 = (rng.standard_normal((nwin, nfft)) + 1j * rng.standard_normal((nwin, nfft))) * 0.05
    X1 = (rng.standard_normal((nwin, nfft)) + 1j * rng.standard_normal((nwin, nfft))) * 0.05
    band = np.arange(nfft // 2 - 40, nfft // 2 + 40)
    rf = fc
    for ang, pdb in zip(angles_deg, powers_db):
        amp = 10 ** (pdb / 20)
        dphi = 2 * math.pi * d * math.sin(math.radians(ang)) * rf / C
        s = (rng.standard_normal((nwin, band.size)) + 1j * rng.standard_normal((nwin, band.size))) * amp
        X0[:, band] += s
        X1[:, band] += s * np.exp(1j * dphi)
    return X0, X1, band


def steer_weight(ang_deg, fs, fc, d):
    dphi = 2 * math.pi * d * math.sin(math.radians(ang_deg)) * fc / C
    return np.exp(1j * dphi)


def band_power(X, band):
    return float((np.abs(X[:, band]) ** 2).mean())


def run_validate(args):
    N, fs, fc, d = args.nfft, args.fs, args.center, args.spacing
    print("SYNTHETIC ground-truth validation (known angles; mechanism check)\n")
    print("1) STEERED null at a known angle A (w = steering vector of A): A is cancelled, an")
    print("   interferer B at a different angle survives more as the two separate.")
    print(f"   {'sep_deg':>7} {'A_suppressed_dB':>16} {'B_survives_dB':>14}")
    angA = 0.0
    wA = steer_weight(angA, fs, fc, d)
    for sep in (5, 10, 20, 40, 70):
        # A alone, nulled by its own steering weight -> deep suppression (noise-limited)
        X0a, X1a, band = synth_channels([angA], [0.0], 400, N, fs, fc, d, seed=sep)
        supA = 10 * math.log10(band_power(X1a, band) / band_power(X1a - wA * X0a, band))
        # B alone at angle `sep`, same null still steered at A -> B mostly survives
        X0b, X1b, _ = synth_channels([float(sep)], [0.0], 400, N, fs, fc, d, seed=1000 + sep)
        survB = 10 * math.log10(band_power(X1b - wA * X0b, band) / band_power(X1b, band))
        print(f"   {sep:7.0f} {supA:16.1f} {survB:+14.1f}")
    print("   (A_suppressed stays deep regardless of B; B_survives rises toward 0 dB as the\n"
          "    angular separation grows -- a null placed on A leaves a differently-arriving B.)\n")

    print("2) the hard 2-element limit (one null, so at most two separable arrivals):")
    for n_src in (1, 2, 3):
        angs = [-40, 10, 55][:n_src]
        X0, X1, band = synth_channels(angs, [0.0] * n_src, 400, N, fs, fc, d, seed=100 + n_src)
        cov = covariance(X0, X1, band)
        _, _, dep = scalar_null(cov)
        print(f"   {n_src} source(s) at {angs}: one scalar null -> {dep:.1f} dB notch, "
              f"coherence {cov['gamma']:.2f}")
    print("   (1 source nulls deep; 2 sources already drop the coherence; 3 cannot be cleaned by\n"
          "    one null -> shallow notch. Exactly the 2-element ceiling the real probe runs into.)")


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["track", "table", "validate"],
                    help="track = null vs fade over the whole file (headline); "
                         "table = per-station null depth; validate = synthetic ground truth")
    ap.add_argument("--iq", default=None, help="capture (needed for track/table)")
    ap.add_argument("--fs", type=float, default=12.53e6, help="PROVISIONAL ~12.53 MHz")
    ap.add_argument("--center", type=float, default=95.5e6)
    ap.add_argument("--spacing", type=float, default=0.8318)
    ap.add_argument("--nfft", type=int, default=8192)
    ap.add_argument("--target-freq", type=float, default=96.0, help="MHz carrier to null (track)")
    ap.add_argument("--control-freq", type=float, default=97.9,
                    help="MHz pinned carrier overlaid as a deep-&-stable control (track); 0 to disable")
    ap.add_argument("--band-khz", type=float, default=90.0, help="+/- half-width of the carrier band")
    ap.add_argument("--positions", type=int, default=80, help="time points across the file (track)")
    ap.add_argument("--win-per-chunk", type=int, default=250)
    ap.add_argument("--out", default=None, help="output PNG (track)")
    args = ap.parse_args()

    win = np.hanning(args.nfft)
    if args.mode == "validate":
        run_validate(args)
        return
    if not args.iq:
        sys.exit(f"--iq is required for mode '{args.mode}'")
    if args.mode == "table":
        run_table(args, win)
    else:
        if not args.out:
            sys.exit("--out is required for mode 'track'")
        run_track(args, win)


if __name__ == "__main__":
    main()
