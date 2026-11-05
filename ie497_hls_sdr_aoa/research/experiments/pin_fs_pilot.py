#!/usr/bin/env python3
"""
pin_fs_pilot.py — pin the capture sample rate from the 19 kHz FM STEREO PILOT.

The sample rate is genuinely UNKNOWN (docs say 5 MHz; the committed CSVs imply ~15 MHz).
The raster-fit approach (pin_sample_rate.py) was inconclusive and biased toward small fs.
This uses a physical fiducial instead: every stereo FM station carries a pure 19.000 kHz
pilot tone in its baseband multiplex. If we FM-demodulate a strong station and locate the
pilot at NORMALIZED frequency f_norm (cycles/sample, which does NOT require knowing fs),
then the true sample rate is simply:

        fs = 19000 Hz / f_norm

Method (read-only, bounded): load one channel; find the strongest few station carriers from a
coarse Welch spectrum; for each, mix it to DC by its normalized center (bin-based, fs-free),
FM-demodulate via inst_freq[n] = arg(x[n]*conj(x[n-1])), take a long FFT of the demodulated
baseband, and find the strongest narrow line in the normalized band where 19 kHz would land
for any plausible fs (4-20 MHz). The 38 kHz (2x) and 57 kHz (3x/RDS) lines, if present at
2x/3x f_norm, confirm it is really the pilot. Independent stations should agree on fs.
If no consistent pilot is found, fs stays UNKNOWN.
"""
import argparse
import math
import numpy as np

PILOT_HZ = 19000.0
FS_MIN, FS_MAX = 4e6, 20e6  # plausible capture-rate bracket -> pilot search band in f_norm


def load_channel(iq_path, n_complex, channel):
    data = np.fromfile(iq_path, dtype=np.complex64, count=2 * n_complex)
    data = data[: (data.size // 2) * 2].reshape(-1, 2)
    return data[:, channel].astype(np.complex128)


def strongest_carriers(x, nfft, top, min_sep_bins):
    """Welch |X|^2, lightly smoothed, return the top-N well-separated bins as signed f_norm."""
    nseg = len(x) // nfft
    acc = np.zeros(nfft)
    win = np.hanning(nfft)
    for i in range(nseg):
        acc += np.abs(np.fft.fft(x[i * nfft:(i + 1) * nfft] * win)) ** 2
    psd = np.fft.fftshift(acc / max(1, nseg))
    sm = np.convolve(psd, np.ones(31) / 31, mode="same")
    order = np.argsort(sm)[::-1]
    kept = []
    for idx in order:
        if 5 < idx < nfft - 5 and all(abs(idx - j) >= min_sep_bins for j in kept):
            kept.append(idx)
        if len(kept) >= top:
            break
    return [(k - nfft / 2) / nfft for k in kept]      # signed cycles/sample


def demod_spectrum(x, f0_norm, fftlen):
    """Mix a station to DC, FM-demodulate, return (|rfft| of the demod baseband, fn, floor)."""
    n = np.arange(len(x))
    bb = x * np.exp(-2j * np.pi * f0_norm * n)        # station -> DC (fs-free shift)
    demod = np.angle(bb[1:] * np.conj(bb[:-1]))       # instantaneous frequency (real)
    L = min(fftlen, len(demod))
    spec = np.abs(np.fft.rfft(demod[:L] * np.hanning(L)))
    fn = np.arange(spec.size) / L                     # cycles/sample
    floor = np.median(spec[(fn > 0.0005) & (fn < 0.02)]) + 1e-12
    return spec, fn, floor, L


def ladder_score(spec, floor, L, fs_hyp):
    """Summed dB prominence of the 19/38/57 kHz stereo ladder at the bins predicted by fs_hyp.
    A real stereo FM baseband at the TRUE fs lights up all three; a wrong fs does not."""
    tot, parts = 0.0, []
    for hz in (PILOT_HZ, 2 * PILOT_HZ, 3 * PILOT_HZ):
        j = int(round((hz / fs_hyp) * L))
        if 2 < j < spec.size - 2:
            p = 20 * math.log10(spec[j - 1:j + 2].max() / floor)
        else:
            p = 0.0
        parts.append(max(0.0, p)); tot += max(0.0, p)
    return tot, parts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq", required=True)
    p.add_argument("--n-complex", type=int, default=1 << 21, help="samples/channel to load")
    p.add_argument("--channel", type=int, default=0, choices=[0, 1])
    p.add_argument("--coarse-fft", type=int, default=8192)
    p.add_argument("--demod-fft", type=int, default=1 << 20)
    p.add_argument("--top", type=int, default=4, help="strongest stations to test")
    p.add_argument("--fs-hyps", default="5,10,12.5,15,16,20", help="candidate fs (MHz) to score")
    args = p.parse_args()

    x = load_channel(args.iq, args.n_complex, args.channel)
    print(f"Loaded {len(x)} samples (ch{args.channel}) from {args.iq}\n")
    carriers = strongest_carriers(x, args.coarse_fft, args.top, args.coarse_fft // 40)
    fs_hyps = [float(v) * 1e6 for v in args.fs_hyps.split(",")]

    # For each strong station, score the 19/38/57 kHz stereo ladder at each candidate fs.
    # The TRUE fs lights up the full ladder (high score) on genuinely stereo stations.
    print("Stereo-ladder prominence (sum of 19/38/57 kHz dB) per candidate fs:\n")
    header = "station_f_norm " + " ".join(f"{h/1e6:>7.1f}MHz" for h in fs_hyps) + "   best"
    print(header)
    best_votes = []
    for f0 in carriers:
        spec, fn, floor, L = demod_spectrum(x, f0, args.demod_fft)
        scores = [ladder_score(spec, floor, L, h)[0] for h in fs_hyps]
        bi = int(np.argmax(scores))
        row = f"{f0:>14.5f} " + " ".join(f"{s:>10.1f}" for s in scores)
        # count a vote only if the ladder is strong AND clearly beats the alternatives
        srt = sorted(scores, reverse=True)
        decisive = srt[0] > 25 and srt[0] > 1.5 * (srt[1] + 1e-9)
        print(row + f"   {fs_hyps[bi]/1e6:.1f}{'*' if decisive else ''}")
        if decisive:
            best_votes.append(fs_hyps[bi])

    print("\n(* = decisive: full ladder, >25 dB, and >1.5x the next-best hypothesis)")
    if best_votes:
        vals, counts = np.unique(best_votes, return_counts=True)
        win = vals[int(np.argmax(counts))]
        print(f"PIN: fs = {win/1e6:.1f} MHz (decisive on {counts.max()} station(s)). "
              f"The documented 5 MHz is {'REFUTED' if win > 7e6 else 'supported'}.")
    else:
        print("No decisive stereo ladder at any candidate fs on these stations.")
        print("Evidence still disfavours 5 MHz (committed-CSV offsets exceed its Nyquist), but a")
        print("precise rate is not cleanly recoverable here -> preserve UNKNOWN; record it per-capture.")


if __name__ == "__main__":
    main()
