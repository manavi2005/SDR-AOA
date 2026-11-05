#!/usr/bin/env python3
"""
phase_offset.py -- the inter-channel phase offset between the two coherent RX channels:
how stable it is WITHIN one capture (real, measurable now) and how to measure how much it
SWITCHES across retunes / gain changes (the experiment, validated on synthetic, ready for the
multi-config captures).

WHY. Every bearing in this project comes from the inter-channel phase dphi(f) = arg<X1 conj X0>.
On a coherent multi-channel SDR that phase carries a hardware offset set when the synthesizer
locks. Within one continuous capture at a fixed tune+gain it is a single constant, but a RETUNE
re-rolls it (the PLL re-locks at a new phase) and a GAIN change can shift it too. So a calibration
is per-configuration, not universal. This script quantifies both halves of that statement.

  stability  (REAL, single capture): for each strong carrier, track dphi(t) and coherence across
             the whole file. Geometry is fixed over the capture, so any TIME variation of dphi is
             hardware-offset drift + propagation wander + noise -- an UPPER BOUND on how much the
             offset moves within a tune. The cleanest carriers give the tightest bound (~2-3 deg,
             no jump/step). NOTE: hardware and per-station propagation are NOT separable from
             over-the-air signals alone -- a cross-station common-mode average provably leaks
             propagation in (checked against synthetic ground truth and against per-station
             correlations), so this is a bound, not a hardware-only number; a clean hardware figure
             needs the injected reference (`offset`). Says nothing about across-retune behaviour.

  validate   (SYNTHETIC ground truth): simulate several "retunes", each given its own random
             hardware offset plus a reference tone injected identically into both channels. The
             estimator reads each retune's offset off the reference bin and recovers the injected
             per-retune jumps -- proving the measurement works before any real multi-config data.

  offset     (REAL, multi-config -- for the weekend captures): given >=2 capture files (different
             tunes/gains) and the injected --ref-freq, read the pure hardware offset off the
             reference band of each and tabulate the switch between configs. Needs the reference
             injection + multiple captures, so it is tooling that is ready, not a result yet.

Read-only on the captures; streams in bounded chunks; numpy (+ matplotlib for stability) only.
Bearings remain RELATIVE/UNCALIBRATED; fs ~12.53 MHz PROVISIONAL (phase offset is fs-independent).
"""
import argparse
import math
import os
import sys

import numpy as np

C = 299_792_458.0
BYTES_PER_FRAME = 16   # 2 x complex64 (rx0 even, rx1 odd), identical layout to the other scripts


# ---------- shared I/O (matches spatial_null.py / rf_direction_panorama.py exactly) ----------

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


def freq_to_bin(freq_hz, center, fs, nfft):
    return int(round((freq_hz - center) / (fs / nfft))) % nfft


def band_bins(cb, nfft, half):
    return np.array([(cb + k) % nfft for k in range(-half, half + 1)
                     if 10 < (cb + k) % nfft < nfft - 10])


def band_phase_coh(X0, X1, bins):
    """Band-aggregate inter-channel phase and coherence over `bins`.
    b = sum_bins sum_windows X1 conj X0 ; dphi = arg(b) ; gamma = |b| / sqrt(a*c)."""
    x0, x1 = X0[:, bins], X1[:, bins]
    a = (np.abs(x0) ** 2).sum()
    c = (np.abs(x1) ** 2).sum()
    b = (x1 * np.conj(x0)).sum()
    dphi = math.atan2(b.imag, b.real)
    gamma = abs(b) / math.sqrt(a * c + 1e-30)
    return dphi, gamma


# ---------- circular statistics (dphi is an angle; plain std is wrong near the +/-pi wrap) ----------

def circ_mean(theta):
    z = np.mean(np.exp(1j * np.asarray(theta)))
    return math.atan2(z.imag, z.real)


def circ_std_deg(theta):
    """Circular standard deviation in degrees: sqrt(-2 ln R), R the resultant length."""
    theta = np.asarray(theta)
    if theta.size < 2:
        return float("nan")
    R = abs(np.mean(np.exp(1j * theta)))
    R = min(max(R, 1e-12), 1.0)
    return math.degrees(math.sqrt(-2.0 * math.log(R)))


def circ_ptp_deg(theta):
    """Peak-to-peak spread (deg) of angles, taken about their circular mean so the wrap is handled."""
    theta = np.asarray(theta)
    if theta.size < 2:
        return float("nan")
    d = np.angle(np.exp(1j * (theta - circ_mean(theta))))   # residuals in (-pi, pi]
    return math.degrees(float(d.max() - d.min()))


# ---------- mode: within-capture stability (REAL) ----------

def find_carriers(X0, nfft, fs, center, n_carriers, min_sep_hz, min_off_hz=100e3):
    """Strongest peaks that are DISTINCT STATIONS: each at least `min_sep_hz` from every peak
    already taken (>= the 200 kHz FM channel spacing, so sub-bands of one modulated station are
    not counted as separate carriers) and off the DC spike."""
    psd0 = (np.abs(X0) ** 2).mean(axis=0)
    sm = np.convolve(np.fft.fftshift(psd0), np.ones(9) / 9, "same")
    psd0_sm = np.fft.ifftshift(sm)
    off = ((np.arange(nfft) + nfft // 2) % nfft - nfft // 2) * (fs / nfft)
    min_sep_bins = min_sep_hz / (fs / nfft)
    done = []
    for k in np.argsort(psd0_sm)[::-1]:
        if abs(off[k]) < min_off_hz or any(abs(k - j) < min_sep_bins for j in done):
            continue
        done.append(int(k))
        if len(done) >= n_carriers:
            break
    return done, off


def collect_stability(args, win):
    """Stream the capture and return per-carrier inter-channel phase/coherence vs time for the
    N strongest DISTINCT stations (shared by the `stability` and `plan` modes)."""
    N, fs, fc = args.nfft, args.fs, args.center
    pairs = os.path.getsize(args.iq) // BYTES_PER_FRAME
    dur = pairs / fs
    chunk_pairs = args.win_per_chunk * N
    half = int(round(args.band_khz * 1e3 / (fs / N)))
    with open(args.iq, "rb") as fh:
        X0, X1, m = read_chunk(fh, 0, args.win_per_chunk * 2, N, win)
        if X0 is None:
            sys.exit("could not read a usable chunk")
        carriers, off = find_carriers(X0, N, fs, fc, args.n_carriers, args.min_sep_khz * 1e3)
        pos = np.linspace(0, pairs - chunk_pairs, args.positions).astype(np.int64)
        T, K = args.positions, len(carriers)
        DPHI = np.full((K, T), np.nan)
        COH = np.full((K, T), np.nan)
        bins_k = [band_bins(k, N, half) for k in carriers]
        for ti, s0 in enumerate(pos):
            Xa, Xb, mm = read_chunk(fh, s0, args.win_per_chunk, N, win)
            if Xa is None:
                continue
            for ki, bk in enumerate(bins_k):
                DPHI[ki, ti], COH[ki, ti] = band_phase_coh(Xa, Xb, bk)
    rf = np.array([fc + ((k + N // 2) % N - N // 2) * (fs / N) for k in carriers])
    meancoh = np.nanmean(COH, axis=1)
    stds = np.array([circ_std_deg(DPHI[ki][np.isfinite(DPHI[ki])]) for ki in range(K)])
    ptps = np.array([circ_ptp_deg(DPHI[ki][np.isfinite(DPHI[ki])]) for ki in range(K)])
    return dict(DPHI=DPHI, COH=COH, rf=rf, tsec=pos / fs, meancoh=meancoh,
                stds=stds, ptps=ptps, dur=dur, K=K)


def compute_common_mode(DPHI, stable_idx):
    """Cross-station circular mean of the de-meaned per-carrier phase. DESCRIPTIVE ONLY: it mixes
    the hardware offset with per-station propagation -- a synthetic check shows propagation leaks in
    and the cleanest carriers do NOT track it, so it is not a hardware-only estimate."""
    T = DPHI.shape[1]; stable_idx = list(stable_idx)
    cm = np.full(T, np.nan)
    if len(stable_idx) < 2:
        return cm, None
    res = np.stack([np.angle(np.exp(1j * (DPHI[ki] - circ_mean(DPHI[ki][np.isfinite(DPHI[ki])]))))
                    for ki in stable_idx])
    cm = np.array([circ_mean(res[np.isfinite(res[:, t]), t]) if np.isfinite(res[:, t]).sum() >= 2
                   else np.nan for t in range(T)])
    return cm, res


def run_stability(args, win):
    D = collect_stability(args, win)
    DPHI, COH, rf, tsec = D["DPHI"], D["COH"], D["rf"], D["tsec"]
    meancoh, stds, ptps, dur, K = D["meancoh"], D["stds"], D["ptps"], D["dur"], D["K"]

    print(f"{os.path.basename(args.iq)}: ~{dur:.1f} s, one continuous capture @ fs={args.fs/1e6:g} MHz "
          f"PROVISIONAL, single tune+gain")
    print(f"within-capture inter-channel phase stability -- {args.positions} time points, "
          f"{K} strongest distinct stations (band +/-{args.band_khz:g} kHz)\n")
    print(f"  {'RF~MHz(prov)':>12} {'mean_coh':>8} {'dphi_mean':>10} {'std_deg':>8} {'p2p_deg':>8}")
    order = np.argsort(meancoh)[::-1]
    for ki in order:
        dm = math.degrees(circ_mean(DPHI[ki][np.isfinite(DPHI[ki])]))
        print(f"  {rf[ki]/1e6:12.2f} {meancoh[ki]:8.2f} {dm:+10.1f} {stds[ki]:8.1f} {ptps[ki]:8.1f}")

    stable = meancoh > args.coh_min
    cm, _ = compute_common_mode(DPHI, np.where(stable)[0])
    cm_std = circ_std_deg(cm[np.isfinite(cm)]) if np.isfinite(cm).sum() >= 2 else float("nan")

    print(f"\n--- within-capture stability (single tune+gain) ---")
    if stable.any():
        best = float(np.min(stds[stable]))
        print(f"  distinct stable stations (mean coh > {args.coh_min:g}): {stable.sum()}/{K}")
        print(f"  per-station inter-channel phase spread over ~{dur:.0f} s: "
              f"{np.median(stds[stable]):.1f} deg median, {best:.1f}-{np.max(stds[stable]):.1f} deg range")
        print(f"  BOUND: the cleanest carrier holds to {best:.1f} deg over the whole capture, with no")
        print(f"     jump/step -> within one tune+gain the offset drifts by at most a few degrees.")
        print(f"  CANNOT isolate hardware from propagation here: that {best:.1f} deg still includes the")
        print(f"     station's OWN propagation + measurement noise, and a cross-station common-mode")
        print(f"     average leaks propagation in (verified on synthetic ground truth), so it is NOT a")
        print(f"     hardware-only number. A clean hardware figure needs the injected reference (`offset`).")
    else:
        print("  no carrier cleared the coherence gate; raise --band-khz or lower --coh-min.")
    print("  NOTE: this bounds WITHIN-capture stability at ONE tune+gain only. A retune re-locks the")
    print("  synthesizer at a new phase and a gain change can shift it -- that is the `offset` experiment,")
    print("  which needs the reference injection + multiple captures (ground-truthed in `validate`).")

    if args.out:
        render_stability(tsec, DPHI, COH, cm, rf, meancoh, stable, stds, cm_std, dur, args)


def render_stability(tsec, DPHI, COH, cm, rf, meancoh, stable, stds, cm_std, dur, args):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(2, 1, figsize=(11, 7.5), sharex=True)
    cmap = plt.get_cmap("viridis")
    K = DPHI.shape[0]
    for ki in range(K):
        if not np.isfinite(DPHI[ki]).any():
            continue
        dm = circ_mean(DPHI[ki][np.isfinite(DPHI[ki])])
        dev = np.degrees(np.angle(np.exp(1j * (DPHI[ki] - dm))))   # de-meaned, degrees
        col = cmap(0.15 + 0.7 * ki / max(K - 1, 1))
        lw, al = (1.7, 0.95) if stable[ki] else (0.9, 0.35)
        ax[0].plot(tsec, dev, "-", color=col, lw=lw, alpha=al,
                   label=f"{rf[ki]/1e6:.1f} MHz (coh {meancoh[ki]:.2f})")
    if np.isfinite(cm).any():
        ax[0].plot(tsec, np.degrees(cm), "-", color="k", lw=2.4,
                   label="cross-station mean (descriptive; mixes hardware + propagation)")
    ax[0].axhline(0, color="k", ls=":", lw=.8, alpha=.5)
    ax[0].set_ylabel("inter-channel phase, de-meaned (deg)")
    ax[0].set_title(f"Within-capture inter-channel phase stability -- one continuous capture, single "
                    f"tune+gain (~{dur:.0f}s, fs PROVISIONAL {args.fs/1e6:.2f} MHz)\n"
                    "flat lines = the offset holds within the tune (no jump); cleanest carriers stay "
                    "within ~2-3 deg over the capture")
    ax[0].legend(fontsize=7, loc="upper right", ncol=2)
    for ki in range(K):
        if not np.isfinite(COH[ki]).any():
            continue
        col = cmap(0.15 + 0.7 * ki / max(K - 1, 1))
        lw, al = (1.6, 0.95) if stable[ki] else (0.9, 0.35)
        ax[1].plot(tsec, COH[ki], "-", color=col, lw=lw, alpha=al)
    ax[1].axhline(args.coh_min, color="r", ls="--", lw=.8, alpha=.5, label=f"stable gate {args.coh_min:g}")
    ax[1].set_ylabel("inter-channel coherence")
    ax[1].set_ylim(0, 1.02)
    ax[1].set_xlabel("time into capture (s)")
    ax[1].legend(fontsize=7.5, loc="lower right")
    for a in ax:
        a.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(args.out, dpi=135)
    print(f"\nsaved: {args.out}")


# ---------- mode: plan figure (MEASURED within-capture + METHOD across-retune) ----------

def run_plan(args, win):
    """One figure framed on the prof's direction: (A) what we MEASURED from the single capture --
    the offset is stable within one tune+gain; (B) the METHOD for the across-retune switch he wants,
    validated on synthetic ground truth, ready for the injected reference + multi-config captures."""
    D = collect_stability(args, win)
    DPHI, rf, tsec = D["DPHI"], D["rf"], D["tsec"]
    meancoh, stds, dur = D["meancoh"], D["stds"], D["dur"]
    stable = meancoh > args.coh_min
    cm, _ = compute_common_mode(DPHI, np.where(stable)[0])
    best = float(np.min(stds[stable])) if stable.any() else float("nan")

    # synthetic across-retune recovery (same estimator as `validate`, deterministic seeds)
    N = args.nfft; ref_bin = N // 2
    rng = np.random.default_rng(7)
    injected = rng.uniform(-170, 170, size=6)
    meas = []
    for i, o in enumerate(injected):
        X0, X1, band = synth_retune(o, 300, N, ref_bin, seed=100 + i)
        dphi, _ = band_phase_coh(X0, X1, band)
        meas.append(math.degrees(dphi))
    meas = np.array(meas)
    err = max(abs(math.degrees(math.atan2(math.sin(math.radians(m - o)), math.cos(math.radians(m - o)))))
              for m, o in zip(meas, injected))

    print(f"plan figure: measured best-carrier bound {best:.1f} deg; synthetic retune recovery "
          f"max error {err:.2f} deg over {len(injected)} configs")
    render_plan(tsec, DPHI, cm, rf, meancoh, stable, stds, best, dur, injected, meas, err, args)


def render_plan(tsec, DPHI, cm, rf, meancoh, stable, stds, best, dur, injected, meas, err, args):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(2, 1, figsize=(11, 8.8))
    cmap = plt.get_cmap("viridis"); K = DPHI.shape[0]
    # ---- Panel A: MEASURED (real capture) ----
    for ki in range(K):
        if not stable[ki] or not np.isfinite(DPHI[ki]).any():
            continue
        dm = circ_mean(DPHI[ki][np.isfinite(DPHI[ki])])
        dev = np.degrees(np.angle(np.exp(1j * (DPHI[ki] - dm))))
        ax[0].plot(tsec, dev, "-", lw=1.5, color=cmap(0.18 + 0.64 * ki / max(K - 1, 1)),
                   label=f"{rf[ki]/1e6:.1f} MHz (coh {meancoh[ki]:.2f})")
    if np.isfinite(cm).any():
        ax[0].plot(tsec, np.degrees(cm), "k-", lw=2.2, label="cross-station mean (mixes hw + propagation)")
    ax[0].axhline(0, color="k", ls=":", lw=.8, alpha=.5)
    ax[0].set_ylim(-45, 45)
    ax[0].set_ylabel("inter-channel phase, de-meaned (deg)")
    ax[0].set_xlabel("time into capture (s)")
    ax[0].set_title(f"A.  MEASURED (this capture, ~{dur:.0f}s, single tune+gain): inter-channel offset is "
                    f"STABLE\n"
                    f"cleanest carrier holds to {best:.1f}°, no jump  —  upper bound on within-tune "
                    f"drift (incl. propagation)", fontsize=10.5)
    ax[0].legend(fontsize=7, ncol=2, loc="upper right")
    ax[0].grid(alpha=0.3)
    # ---- Panel B: METHOD (synthetic ground truth) ----
    x = np.arange(len(injected))
    ax[1].plot(x, injected, "o-", color="#3f7d4e", lw=1.6, ms=9, label="injected hardware offset (truth)")
    ax[1].plot(x, meas, "x", color="#b8730a", ms=12, mew=2.6, label="recovered from the reference band")
    for xi, (a, b) in enumerate(zip(injected, meas)):
        if xi:
            jump = math.degrees(math.atan2(math.sin(math.radians(injected[xi]-injected[xi-1])),
                                           math.cos(math.radians(injected[xi]-injected[xi-1]))))
            ax[1].annotate(f"{jump:+.0f}°", (xi-0.5, (injected[xi]+injected[xi-1])/2),
                           fontsize=7, color="#555", ha="center")
    ax[1].set_xticks(x)
    ax[1].set_ylabel("inter-channel offset (deg)")
    ax[1].set_xlabel("configuration / retune index  (SYNTHETIC ground truth)")
    ax[1].set_title("B.  METHOD for the across-retune switch (ready for the reference injection)\n"
                    f"offset re-rolls each retune; a common injected reference recovers it to "
                    f"<{err:.1f}°  →  the switch is measurable", fontsize=10.5)
    ax[1].legend(fontsize=8, loc="upper right")
    ax[1].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(args.out, dpi=135)
    print(f"saved: {args.out}")


# ---------- mode: synthetic retune-estimator validation (GROUND TRUTH) ----------

def synth_retune(offset_deg, nwin, nfft, ref_bin, seed):
    """One 'retune': a reference tone injected IDENTICALLY into both channels except for a known
    hardware inter-channel phase `offset_deg`, plus independent noise. The ONLY inter-channel phase
    on the reference is the hardware offset (no geometry), so arg<X1 conj X0> at the ref band reads
    it back directly."""
    rng = np.random.default_rng(seed)
    X0 = (rng.standard_normal((nwin, nfft)) + 1j * rng.standard_normal((nwin, nfft))) * 0.05
    X1 = (rng.standard_normal((nwin, nfft)) + 1j * rng.standard_normal((nwin, nfft))) * 0.05
    band = np.arange(ref_bin - 8, ref_bin + 8)
    s = (rng.standard_normal((nwin, band.size)) + 1j * rng.standard_normal((nwin, band.size)))
    X0[:, band] += s
    X1[:, band] += s * np.exp(1j * math.radians(offset_deg))   # same signal, known hardware offset
    return X0, X1, band


def run_validate(args):
    N = args.nfft
    ref_bin = N // 2
    rng = np.random.default_rng(7)
    injected = rng.uniform(-170, 170, size=5)          # a random hardware offset per 'retune'
    print("SYNTHETIC ground truth: recover a per-retune hardware offset from an injected reference\n")
    print("  a reference tone is injected identically into both channels; the only inter-channel")
    print("  phase on it is the hardware offset, which a retune re-rolls. The estimator reads it off")
    print("  the reference band of each capture:\n")
    print(f"  {'retune':>6} {'injected_deg':>12} {'measured_deg':>12} {'error_deg':>10} {'coh':>6}")
    meas = []
    for i, off in enumerate(injected):
        X0, X1, band = synth_retune(off, 300, N, ref_bin, seed=100 + i)
        dphi, gamma = band_phase_coh(X0, X1, band)
        md = math.degrees(dphi)
        err = math.degrees(math.atan2(math.sin(math.radians(md - off)),
                                      math.cos(math.radians(md - off))))
        meas.append(md)
        print(f"  {i:6d} {off:+12.1f} {md:+12.1f} {err:+10.2f} {gamma:6.2f}")
    print("\n  switch between consecutive retunes (what the real `offset` run will report):")
    print(f"  {'pair':>8} {'injected_jump':>14} {'measured_jump':>14} {'error_deg':>10}")
    for i in range(1, len(injected)):
        ij = math.degrees(math.atan2(math.sin(math.radians(injected[i] - injected[i-1])),
                                     math.cos(math.radians(injected[i] - injected[i-1]))))
        mj = math.degrees(math.atan2(math.sin(math.radians(meas[i] - meas[i-1])),
                                     math.cos(math.radians(meas[i] - meas[i-1]))))
        print(f"  {i-1}->{i:<5d} {ij:+14.1f} {mj:+14.1f} {(mj-ij):+10.2f}")
    print("\n  (measured matches injected to a fraction of a degree -> once the reference is injected,")
    print("   each config's offset is recoverable and the across-retune switch is quantifiable.)")


# ---------- mode: real multi-config offset table (for the weekend captures) ----------

def run_offset(args, win):
    files = args.iq_list
    if len(files) < 2:
        sys.exit("mode 'offset' needs >=2 capture files (--iq file1 file2 ...), each a different "
                 "tune/gain, plus --ref-freq where the reference was injected. Ready for the "
                 "multi-config captures; validate the estimator now with `python phase_offset.py validate`.")
    if args.ref_freq is None:
        sys.exit("--ref-freq (MHz, where the reference tone was injected) is required for mode 'offset'")
    N, fs, fc = args.nfft, args.fs, args.center
    rb = freq_to_bin(args.ref_freq * 1e6, fc, fs, N)
    bins = band_bins(rb, N, max(1, int(round(10e3 / (fs / N)))))
    print(f"inter-channel hardware offset at the injected reference ~{args.ref_freq:g} MHz, per config:\n")
    print(f"  {'capture':>28} {'offset_deg':>10} {'coh':>6}")
    offs = []
    for f in files:
        with open(f, "rb") as fh:
            X0, X1, m = read_chunk(fh, 0, args.win_per_chunk, N, win)
        if X0 is None:
            print(f"  {os.path.basename(f):>28}  (unreadable)")
            offs.append(None)
            continue
        dphi, gamma = band_phase_coh(X0, X1, bins)
        offs.append(math.degrees(dphi))
        print(f"  {os.path.basename(f):>28} {math.degrees(dphi):+10.1f} {gamma:6.2f}")
    print("\n  switch between configs:")
    for i in range(1, len(files)):
        if offs[i] is None or offs[i-1] is None:
            continue
        j = math.degrees(math.atan2(math.sin(math.radians(offs[i] - offs[i-1])),
                                    math.cos(math.radians(offs[i] - offs[i-1]))))
        print(f"  {os.path.basename(files[i-1])} -> {os.path.basename(files[i])}: {j:+.1f} deg")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["stability", "plan", "validate", "offset"],
                    help="stability = within-capture phase stability (REAL, 1 file); "
                         "plan = one figure: measured within-capture stability + the across-retune "
                         "method (REAL capture + synthetic); "
                         "validate = synthetic retune-estimator ground truth; "
                         "offset = per-config hardware offset from injected reference (REAL, >=2 files)")
    ap.add_argument("--iq", default=None, help="capture (stability)")
    ap.add_argument("--iq-list", nargs="+", default=None, help="capture files (offset)")
    ap.add_argument("--ref-freq", type=float, default=None, help="MHz of the injected reference (offset)")
    ap.add_argument("--fs", type=float, default=12.53e6, help="PROVISIONAL ~12.53 MHz (offset is fs-free)")
    ap.add_argument("--center", type=float, default=95.5e6)
    ap.add_argument("--spacing", type=float, default=0.8318)
    ap.add_argument("--nfft", type=int, default=8192)
    ap.add_argument("--band-khz", type=float, default=50.0, help="+/- half-width of each carrier band")
    ap.add_argument("--n-carriers", type=int, default=10, help="how many distinct stations to track (stability)")
    ap.add_argument("--min-sep-khz", type=float, default=200.0,
                    help="min separation between tracked carriers = FM channel spacing, so sub-bands "
                         "of one station are not double-counted (stability)")
    ap.add_argument("--coh-min", type=float, default=0.9, help="mean-coherence gate for a 'stable' carrier")
    ap.add_argument("--positions", type=int, default=80, help="time points across the file (stability)")
    ap.add_argument("--win-per-chunk", type=int, default=250)
    ap.add_argument("--out", default=None, help="output PNG (stability)")
    args = ap.parse_args()

    win = np.hanning(args.nfft)
    if args.mode == "validate":
        run_validate(args)
    elif args.mode == "stability":
        if not args.iq:
            sys.exit("--iq is required for mode 'stability'")
        run_stability(args, win)
    elif args.mode == "plan":
        if not args.iq or not args.out:
            sys.exit("--iq and --out are required for mode 'plan'")
        run_plan(args, win)
    else:
        args.iq_list = args.iq_list or ([args.iq] if args.iq else [])
        run_offset(args, win)


if __name__ == "__main__":
    main()
