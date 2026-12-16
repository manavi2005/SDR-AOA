#!/usr/bin/env python3
"""
adsb_twochan.py -- first-look at a coherent two-channel 1090 MHz ADS-B capture.

Experiment 1 of the ADS-B AoA pivot: load two raw IQ channels, find the
inter-channel sample lag (the start-offset "sync"), and measure per-bin
inter-channel coherence, so we can tell (a) whether the two receivers are
actually coherent and (b) how healthy / clipped the capture is.

FORMAT NOTE (verified 2026-12-16 on the first capture set, md/adsb):
  - rx1.dat / rx2.dat are SIGNED 8-bit interleaved I/Q (cs8), NOT the RTL-SDR
    native cu8. Reading them as cu8 adds a ~127-count DC offset that fakes
    "100% clipping" and destroys inter-channel phase. In cs8 they read back at
    a healthy ~-11 dBFS with <1% near-clip.
  - RX_RTLSDR1.dat is cu8 (rtl_sdr native, DC ~127) -- a different, quieter
    receiver, NOT part of the coherent rx1/rx2 pair. Pass --format cu8 for it.

Sample rate is still PROVISIONAL (not yet pinned from a reference / ADS-B
preamble); it only labels the frequency axis, not the inter-channel phase.
Any bearing/phase derived here is RELATIVE / UNCALIBRATED. Read-only, bounded
reads (never loads a whole multi-GB file).
"""
import argparse
import numpy as np


def load_iq(path, fmt, n, off=0):
    """Read n complex samples starting at complex-sample index `off` (1 byte per I or Q)."""
    if fmt == "cs8":
        b = np.fromfile(path, dtype=np.int8, count=n * 2, offset=off * 2).astype(np.float32) / 128.0
    elif fmt == "cu8":
        b = (np.fromfile(path, dtype=np.uint8, count=n * 2, offset=off * 2).astype(np.float32) - 127.4) / 128.0
    else:
        raise ValueError(f"unknown format {fmt!r}")
    return b[0::2] + 1j * b[1::2]


def find_lag(x1, x2, win=1_000_000):
    """Integer inter-channel lag in samples via FFT cross-correlation on a window.
    Positive lag => x1 is delayed relative to x2. Also returns a sharpness ratio
    (peak/mean); a value near 1 means no common signal was found."""
    win = min(win, len(x1), len(x2))
    a = x1[:win] - x1[:win].mean()
    b = x2[:win] - x2[:win].mean()
    c = np.abs(np.fft.ifft(np.fft.fft(a) * np.conj(np.fft.fft(b))))
    k = int(np.argmax(c))
    lag = k - win if k > win // 2 else k
    return lag, float(c.max() / (c.mean() + 1e-30))


def coherence(x1, x2, nfft=65536):
    """Welch magnitude-squared coherence |gamma|(f) between the two channels."""
    nw = min(len(x1), len(x2)) // nfft
    s11 = np.zeros(nfft)
    s22 = np.zeros(nfft)
    s12 = np.zeros(nfft, complex)
    for i in range(nw):
        a = np.fft.fft(x1[i * nfft:(i + 1) * nfft])
        b = np.fft.fft(x2[i * nfft:(i + 1) * nfft])
        s11 += np.abs(a) ** 2
        s22 += np.abs(b) ** 2
        s12 += a * np.conj(b)
    g = np.abs(s12) / np.sqrt(s11 * s22 + 1e-12)
    return g, s11, s12, nw


def main():
    ap = argparse.ArgumentParser(description="two-channel ADS-B capture: sync + coherence first look")
    ap.add_argument("--rx1", required=True)
    ap.add_argument("--rx2", required=True)
    ap.add_argument("--format", default="cs8", choices=["cs8", "cu8"])
    ap.add_argument("--n", type=int, default=4_000_000, help="complex samples/channel to analyze")
    ap.add_argument("--offset", type=int, default=0, help="start sample offset into each file")
    ap.add_argument("--fs", type=float, default=None, help="sample rate Hz (PROVISIONAL; axis label only)")
    ap.add_argument("--nfft", type=int, default=65536)
    args = ap.parse_args()

    x1 = load_iq(args.rx1, args.format, args.n, args.offset)
    x2 = load_iq(args.rx2, args.format, args.n, args.offset)
    n = min(len(x1), len(x2))
    if n < args.nfft:
        raise SystemExit(f"only {n} samples read (file shorter than offset+n, or wrong path)")
    x1, x2 = x1[:n], x2[:n]

    def pdb(x):
        return 10 * np.log10(np.mean(np.abs(x) ** 2) + 1e-12)

    def clipfrac(x):
        return float(np.mean((np.abs(x.real) > 0.95) | (np.abs(x.imag) > 0.95)))

    print(f"format={args.format}  n={n:,}  offset={args.offset:,}")
    print(f"  rx1 power {pdb(x1):+.1f} dBFS  near-clip {clipfrac(x1) * 100:.1f}%"
          f"   rx2 power {pdb(x2):+.1f} dBFS  near-clip {clipfrac(x2) * 100:.1f}%")

    lag, sharp = find_lag(x1, x2)
    print(f"  inter-channel lag = {lag} samples  (xcorr peak/mean = {sharp:.1f}; ~1 means no common signal)")

    g, s11, s12, nw = coherence(x1, x2, args.nfft)
    floor = 1.0 / np.sqrt(max(nw, 1))  # approx coherence bias floor for nw windows
    kpk = int(np.argmax(s11))
    foff = (kpk + args.nfft // 2) % args.nfft - args.nfft // 2
    hz = f" ({foff * args.fs / args.nfft / 1e3:+.1f} kHz)" if args.fs else ""
    print(f"  coherence over {nw} windows (incoherent-noise floor ~{floor:.2f}):")
    print(f"    max |gamma| {g.max():.3f}   median {np.median(g):.3f}   bins>0.5 {int((g > 0.5).sum())}/{args.nfft}")
    print(f"    strongest-power bin: offset {foff}{hz}  |gamma| {g[kpk]:.3f}  dphi {np.degrees(np.angle(s12[kpk])):+.1f} deg")
    verdict = "COHERENT pair" if g.max() > 0.6 else "could NOT confirm coherence (max|gamma| low)"
    print(f"  verdict: {verdict}")


if __name__ == "__main__":
    main()
