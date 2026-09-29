#!/usr/bin/env python3
"""
multipath_probe.py — confirm (or rule out) multipath on each station by measuring how the
inter-antenna phase varies ACROSS a station's own bandwidth.

WHY
---
The self-calibration solve showed 5 stations are mutually consistent with one receiver+
orientation while 3 (WYHI, WIVR, WERV-FM) are not. Two explanations remain for the bad
ones: multipath, or wrong assumptions. This probe distinguishes them from first principles.

PHYSICS
-------
The inter-antenna phase difference is dphi(f) = 2*pi*f*tau_geo, where tau_geo is the
geometric delay across the array (a few ns for a 0.83 m baseline). Over a single FM
station's ~150 kHz band that is a fractional bandwidth of ~0.15%, so a DIRECT-PATH signal
has an essentially FLAT phase across the band -> the derived angle theta is the same in
every subband. MULTIPATH adds a delayed reflection; direct + reflected interfere
differently at different frequencies (frequency-selective / comb fading), so the measured
phase -- and thus theta -- VARIES across the band. That variation is the multipath signature.

The cross-spectrum X1 * conj(X0) cancels the (common) FM modulation and leaves the
inter-antenna channel phase, which is what we want. Averaging the cross-spectrum over many
windows drives down random noise while preserving the (stationary) multipath structure, so
a large ACROSS-SUBBAND spread that survives averaging -- on a station with strong signal --
is structural multipath, not noise.

READS the raw 2-channel interleaved complex64 capture directly (same layout the C++ reads:
rx0[0], rx1[0], rx0[1], rx1[1], ...). Touches none of the C++ pipeline.
"""

import argparse
import csv
import math
import statistics
import sys
from collections import defaultdict
import numpy as np

C = 299_792_458.0


def load_trusted(csv_path, min_windows):
    """Per trusted station: median detected RF freq (Hz), window count, theta stats."""
    by = defaultdict(list)
    with open(csv_path) as f:
        for r in csv.DictReader(f):
            by[r["station_id"]].append(r)
    out = []
    for sid, rs in by.items():
        trusted = sum(1 for r in rs if r.get("trusted_for_aoa") == "YES")
        freqs, thetas = [], []
        for r in rs:
            try:
                freqs.append(float(r["station_freq_hz"]))
                t = float(r["theta_calibrated_deg"])
                if not math.isnan(t):
                    thetas.append(t)
            except (ValueError, KeyError):
                pass
        if trusted > 0 and len(thetas) >= min_windows and freqs:
            out.append({"id": sid, "freq": statistics.median(freqs), "n": len(thetas),
                        "theta_med": statistics.median(thetas),
                        "theta_std": statistics.pstdev(thetas) if len(thetas) > 1 else 0.0})
    return out


def probe(iq_path, fs, rf_center, N, W, spacing, band_hz, subbands, stations):
    # Read only the windows we need from the front of the (possibly huge) capture.
    need = W * 2 * N
    data = np.fromfile(iq_path, dtype=np.complex64, count=need)
    full = data.size // (2 * N)
    if full == 0:
        sys.exit("Not enough samples in %s" % iq_path)
    data = data[:full * 2 * N].reshape(full, 2 * N)
    rx0 = data[:, 0::2]
    rx1 = data[:, 1::2]
    win = np.hanning(N)
    X0 = np.fft.fft(rx0 * win, axis=1)
    X1 = np.fft.fft(rx1 * win, axis=1)
    cross = X1 * np.conj(X0)                    # (W,N) per-window cross-spectrum
    csum_bin = cross.sum(axis=0)                # (N,) coherent sum across windows
    cmag_bin = np.abs(cross).sum(axis=0)        # (N,) incoherent sum
    # Coherence in [0,1]: 1 = inter-antenna phase perfectly stable across windows (real
    # signal, direct OR multipath); ~0 = random (noise). This is the right confidence
    # metric -- multipath stays coherent, only its phase varies with frequency.
    coh_bin = np.abs(csum_bin) / np.maximum(cmag_bin, 1e-12)
    bin_hz = fs / N

    results = []
    for s in stations:
        cbin = int(round((s["freq"] - rf_center) * N / fs))
        half = int((band_hz / 2) / bin_hz)
        lo, hi = max(1, cbin - half), min(N // 2 - 1, cbin + half)
        edges = np.linspace(lo, hi, subbands + 1).astype(int)
        lam = C / s["freq"]
        th_sb, coh_sb = [], []
        for k in range(subbands):
            a, b = edges[k], max(edges[k] + 1, edges[k + 1])
            csum = csum_bin[a:b].sum()
            x = np.angle(csum) * lam / (2 * math.pi * spacing)
            th_sb.append(math.degrees(math.asin(max(-1.0, min(1.0, x)))))
            coh_sb.append(float(np.mean(coh_bin[a:b])))
        # Only compare subbands whose phase is trustworthy (coherent across windows).
        good = [t for t, c in zip(th_sb, coh_sb) if c >= 0.5]
        spread = (max(good) - min(good)) if len(good) >= 2 else float("nan")
        results.append({**s, "sub_theta": th_sb, "sub_coh": coh_sb, "spread": spread,
                        "coh": float(np.mean(coh_sb)), "n_good": len(good)})
    return results, full


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--iq", required=True, help="raw 2-channel interleaved complex64 capture")
    p.add_argument("--from-csv", required=True, help="analyze_multistation CSV (for station freqs)")
    p.add_argument("--sample-rate", type=float, default=15_000_000.0)
    p.add_argument("--rf-center", type=float, default=95_500_000.0)
    p.add_argument("--spacing", type=float, default=0.8318)
    p.add_argument("--fft-len", type=int, default=8192)
    p.add_argument("--windows", type=int, default=100)
    p.add_argument("--band-hz", type=float, default=150_000.0)
    p.add_argument("--subbands", type=int, default=6)
    p.add_argument("--min-windows", type=int, default=5)
    p.add_argument("--flat-deg", type=float, default=6.0, help="spread below this = flat/clean")
    p.add_argument("--vary-deg", type=float, default=15.0, help="spread above this = multipath")
    args = p.parse_args()

    stations = load_trusted(args.from_csv, args.min_windows)
    if not stations:
        sys.exit("No trusted stations found in %s" % args.from_csv)
    res, used = probe(args.iq, args.sample_rate, args.rf_center, args.fft_len,
                      args.windows, args.spacing, args.band_hz, args.subbands, stations)

    res.sort(key=lambda r: (r["spread"] if not math.isnan(r["spread"]) else 1e9))
    print("Per-subband multipath probe: %d windows of %s, %d subbands across %.0f kHz\n"
          % (used, args.iq, args.subbands, args.band_hz / 1e3))
    print("%-9s %5s %7s %6s %11s   %s"
          % ("station", "n", "t_std", "coh", "band-spread", "theta per subband (coh)"))
    for r in res:
        if r["coh"] < 0.4 or r["n_good"] < 2:
            verdict = "weak/incoherent (inconclusive)"
        elif r["spread"] <= args.flat_deg:
            verdict = "FLAT -> clean direct path"
        elif r["spread"] >= args.vary_deg:
            verdict = "VARYING -> multipath"
        else:
            verdict = "borderline"
        subs = " ".join("%3.0f(%.1f)" % (t, c) for t, c in zip(r["sub_theta"], r["sub_coh"]))
        sp = "  nan" if math.isnan(r["spread"]) else "%5.0f" % r["spread"]
        print("%-9s %5d %6.1f %6.2f %10s   %-30s [%s]"
              % (r["id"], r["n"], r["theta_std"], r["coh"], sp, verdict, subs))

    print("\nEach subband cell is theta(coherence). Read only high-coherence (>=0.5) subbands.")
    print("FLAT high-coherence band = clean direct path (a wrong theta there is geometry/")
    print("orientation, not multipath). VARYING with high coherence = frequency-selective")
    print("multipath. Low overall coherence = too weak to judge.")


if __name__ == "__main__":
    main()
