#!/usr/bin/env python3
"""
pin_sample_rate.py — empirically constrain the capture sample rate (and center) from the IQ.

WHY: the capture's sample rate is genuinely UNKNOWN. The recording flowgraph and MATLAB
reference document 5 MHz, but the committed analysis CSVs place stations at offsets up to
+-7 MHz, which requires fs/2 > 7 MHz (fs ~ 15 MHz). The two values disagree by 3x, and if
5 MHz were correct every station identity in the results is mislabeled ~3x. The rate is a
free CLI argument that only affects bin->frequency labeling, so it was never recorded.

METHOD (read-only, bounded): take a long Welch magnitude spectrum of one channel of a real
capture, detect the strongest well-separated carrier peaks, and for a grid of candidate
(sample_rate, center_freq) hypotheses, map each peak to an absolute RF frequency and measure
how well the set lands on the real 200 kHz US FM channel raster (odd-tenth MHz, 87.9..107.9).
The hypothesis whose peaks sit on real channels with the smallest residual is the likely
capture rate. If no hypothesis fits cleanly, the honest answer is UNKNOWN.

This does NOT prove the rate; it provides spectral evidence. Preserve UNKNOWN if ambiguous.
"""
import argparse
import numpy as np

FM_LO, FM_HI, FM_STEP = 87.9e6, 107.9e6, 200e3  # US FM channel raster (odd tenths)


def welch_mag(iq_path, n, windows, channel):
    """Welch-averaged magnitude spectrum of one de-interleaved channel (bounded read)."""
    data = np.fromfile(iq_path, dtype=np.complex64, count=windows * 2 * n)
    full = data.size // (2 * n)
    data = data[: full * 2 * n].reshape(full, 2 * n)
    ch = data[:, channel::2]                      # 0 -> rx0, 1 -> rx1
    win = np.hanning(n)
    psd = (np.abs(np.fft.fft(ch * win, axis=1)) ** 2).mean(axis=0)
    return np.fft.fftshift(psd), full             # shifted so index 0 is most-negative freq


def find_peaks(psd_db, min_sep, k_mad, top):
    """Prominent local maxima: above median + k*MAD, enforce min bin separation, take top-N."""
    med = np.median(psd_db)
    mad = np.median(np.abs(psd_db - med)) + 1e-9
    thresh = med + k_mad * mad
    cand = [i for i in range(1, len(psd_db) - 1)
            if psd_db[i] > thresh and psd_db[i] >= psd_db[i - 1] and psd_db[i] >= psd_db[i + 1]]
    cand.sort(key=lambda i: psd_db[i], reverse=True)
    kept = []
    for i in cand:
        if all(abs(i - j) >= min_sep for j in kept):
            kept.append(i)
        if len(kept) >= top:
            break
    return sorted(kept)


def raster_residual(freqs_hz):
    """RMS distance (Hz) of each frequency to the nearest valid FM channel center."""
    nearest = FM_LO + np.round((freqs_hz - FM_LO) / FM_STEP) * FM_STEP
    resid = freqs_hz - nearest
    in_band = (freqs_hz >= FM_LO - 1e5) & (freqs_hz <= FM_HI + 1e5)
    return resid[in_band], nearest[in_band], in_band


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq", required=True)
    p.add_argument("--fft-len", type=int, default=8192)
    p.add_argument("--windows", type=int, default=800)
    p.add_argument("--channel", type=int, default=0, choices=[0, 1])
    p.add_argument("--fs-grid", default="4,5,6,10,12,15,16",
                   help="candidate sample rates in MHz")
    p.add_argument("--centers", default="95.5,98.0", help="candidate center freqs in MHz")
    p.add_argument("--top-peaks", type=int, default=14)
    args = p.parse_args()

    n = args.fft_len
    psd, used = welch_mag(args.iq, n, args.windows, args.channel)
    psd_db = 10 * np.log10(psd + 1e-20)
    # FM broadcast signals are broad humps (~+-100 kHz), not narrow lines: smooth to the
    # station scale so each station becomes one detectable bump before finding maxima.
    sm = max(9, n // 256)
    kern = np.ones(sm) / sm
    psd_db = np.convolve(psd_db, kern, mode="same")
    print(f"PSD(dB): median {np.median(psd_db):.1f}, max {psd_db.max():.1f}, "
          f"p95 {np.percentile(psd_db, 95):.1f} (smoothing {sm} bins)")
    peaks = find_peaks(psd_db, min_sep=max(20, n // 200), k_mad=3.0, top=args.top_peaks)
    # shifted-bin index -> signed fractional frequency (cycles/sample in [-0.5, 0.5))
    frac = (np.array(peaks) - n / 2) / n
    print(f"Welch PSD of {args.iq} ch{args.channel}: {used} windows x {n}-pt; "
          f"{len(peaks)} candidate carrier peaks\n")

    fs_list = [float(x) * 1e6 for x in args.fs_grid.split(",")]
    centers = [float(x) * 1e6 for x in args.centers.split(",")]
    print(f"{'fs(MHz)':>8} {'center(MHz)':>11} {'peaks_in_band':>14} {'on_raster(<20kHz)':>17} {'rms_resid(kHz)':>15}")
    results = []
    for fs in fs_list:
        for c in centers:
            freqs = c + frac * fs
            resid, nearest, in_band = raster_residual(freqs)
            if resid.size == 0:
                continue
            on_raster = int(np.sum(np.abs(resid) < 20e3))
            rms = float(np.sqrt(np.mean(resid ** 2)) / 1e3)
            results.append((fs, c, int(in_band.sum()), on_raster, rms))
            print(f"{fs/1e6:>8.1f} {c/1e6:>11.1f} {int(in_band.sum()):>14} {on_raster:>17} {rms:>15.1f}")

    if results:
        # best = most peaks on the real raster, then smallest residual
        best = sorted(results, key=lambda r: (-r[3], r[4]))[0]
        fs, c = best[0], best[1]
        print(f"\nBest-fit hypothesis: fs = {fs/1e6:.1f} MHz, center = {c/1e6:.1f} MHz "
              f"({best[3]} of {best[2]} in-band peaks on the FM raster, {best[4]:.1f} kHz RMS)")
        freqs = c + frac * fs
        print("Implied strong-station frequencies (MHz):",
              ", ".join(f"{f/1e6:.1f}" for f in sorted(freqs) if FM_LO - 1e5 <= f <= FM_HI + 1e5))
        print("\nINTERPRETATION: a clear winner with many peaks on-raster and low residual is")
        print("evidence for that rate; a flat/ambiguous table means the rate stays UNKNOWN.")


if __name__ == "__main__":
    main()
