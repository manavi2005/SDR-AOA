#!/usr/bin/env python3
"""
hd_vs_analog.py — test, on an existing capture, whether HD (IBOC) sidebands correlate
more cleanly between the two antennas than the analog FM core, and whether the analog
correlation quality depends on program content ("quiet audio correlates poorly").

This operationalizes the hypothesis that HD FM is more amenable to AoA than analog FM:
  - analog FM is "a victim of the raw audio": during quiet passages the signal collapses
    toward a pure carrier (narrowband), and a steady/periodic program gives an ambiguous
    (periodic) correlation, so the inter-antenna correlation is content-dependent;
  - HD's OFDM sidebands are wideband and noise-like regardless of program, so they should
    correlate consistently.

METRIC — inter-channel magnitude-squared coherence (MSC), the standard measure of how
cleanly two channels correlate at a frequency (Welch-averaged over W windows):
    MSC(f) = |sum_w X1_w conj(X0_w)|^2 / (sum_w |X0_w|^2 * sum_w |X1_w|^2),   in [0, 1].
MSC ~ 1 means the two antennas carry the same signal with a stable phase relationship
(clean, usable for AoA); MSC ~ 0 means noise (no usable correlation). A high MSC in the
HD band shows the two antennas correlate cleanly THERE, but does NOT by itself confirm IBOC:
adjacent-channel leakage from a +/-200 kHz neighbour gives the same high-MSC signature, so the
script also checks the sideband-vs-host power sign and up/lower symmetry to flag contamination.
(On this capture the apparent HD-band energy was such leakage, not verified IBOC.)

REGIONS per station (offsets from the detected carrier, bin = fs/N):
  carrier:   +/- CARRIER_HALF_HZ            (the FM carrier/pilot; always coherent, narrowband)
  analog:    CARRIER_HALF..ANALOG_HALF_HZ   (the audio-modulated skirts; content-dependent)
  HD:        HD_LO_HZ..HD_HI_HZ             (the IBOC OFDM shoulders, ~129-199 kHz)
reads the raw 2-channel interleaved complex64 capture; touches none of the C++ pipeline.
"""
import argparse
import csv
import math
import os
import statistics
import sys
from collections import defaultdict
import numpy as np

C = 299_792_458.0


def load_stations(csv_path, min_windows):
    by = defaultdict(list)
    with open(csv_path) as f:
        for r in csv.DictReader(f):
            by[r["station_id"]].append(r)
    out = []
    for sid, rs in by.items():
        trusted = sum(1 for r in rs if r.get("trusted_for_aoa") == "YES")
        freqs = []
        for r in rs:
            try:
                freqs.append(float(r["station_freq_hz"]))
            except (ValueError, KeyError):
                pass
        if trusted > 0 and len(freqs) >= min_windows:
            out.append({"id": sid, "freq": statistics.median(freqs), "n": len(freqs)})
    return out


def msc(X0, X1, bins):
    """Power-weighted mean magnitude-squared coherence over a set of frequency bins."""
    if len(bins) == 0:
        return float("nan"), 0.0
    x0, x1 = X0[:, bins], X1[:, bins]
    s01 = (x1 * np.conj(x0)).sum(axis=0)
    s00 = (np.abs(x0) ** 2).sum(axis=0)
    s11 = (np.abs(x1) ** 2).sum(axis=0)
    per_bin = (np.abs(s01) ** 2) / (s00 * s11 + 1e-30)
    w = s00 + s11
    return float(np.average(per_bin, weights=w)), float(w.sum())


def band_bins(center_bin, lo_hz, hi_hz, bin_hz, nyq, both_sides=True):
    """Valid FFT bins in [lo_hz, hi_hz] offset from the carrier (one or both sides)."""
    lo, hi = int(round(lo_hz / bin_hz)), int(round(hi_hz / bin_hz))
    out = []
    for sign in ((1, -1) if both_sides else (1,)):
        for k in range(lo, hi + 1):
            b = center_bin + sign * k
            if 10 < b < nyq:
                out.append(b)
    return sorted(set(out))


def main():
    default_csv = os.path.join(os.path.dirname(__file__), "..", "output",
                               "multistation_aoa_calibrated.csv")
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--iq", required=True, help="raw 2-channel interleaved complex64 capture")
    p.add_argument("--from-csv", default=default_csv, help="CSV with station carrier freqs")
    p.add_argument("--sample-rate", type=float, default=15_000_000.0)
    p.add_argument("--rf-center", type=float, default=95_500_000.0)
    p.add_argument("--fft-len", type=int, default=8192)
    p.add_argument("--windows", type=int, default=400)
    p.add_argument("--min-windows", type=int, default=5)
    p.add_argument("--carrier-half-hz", type=float, default=4_000.0)
    p.add_argument("--analog-half-hz", type=float, default=75_000.0)
    p.add_argument("--hd-lo-hz", type=float, default=129_000.0)
    p.add_argument("--hd-hi-hz", type=float, default=199_000.0)
    p.add_argument("--blocks", type=int, default=10, help="time blocks for the content test")
    p.add_argument("--hd-present-msc", type=float, default=0.35,
                   help="HD band MSC above this means HD is actually present to compare")
    args = p.parse_args()

    stations = load_stations(args.from_csv, args.min_windows)
    if not stations:
        sys.exit("No trusted stations with carrier freqs in %s" % args.from_csv)

    N, W = args.fft_len, args.windows
    data = np.fromfile(args.iq, dtype=np.complex64, count=W * 2 * N)
    full = data.size // (2 * N)
    if full < args.blocks:
        sys.exit("Not enough samples in %s" % args.iq)
    data = data[:full * 2 * N].reshape(full, 2 * N)
    win = np.hanning(N)
    X0 = np.fft.fft(data[:, 0::2] * win, axis=1)
    X1 = np.fft.fft(data[:, 1::2] * win, axis=1)
    bin_hz = args.sample_rate / N
    nyq = N // 2

    def band_power(bins):
        if not bins:
            return 0.0
        return float((np.abs(X0[:, bins]) ** 2 + np.abs(X1[:, bins]) ** 2).mean() * len(bins))

    def one_side(cb, lo_hz, hi_hz, sign):
        lo, hi = int(round(lo_hz / bin_hz)), int(round(hi_hz / bin_hz))
        return [cb + sign * k for k in range(lo, hi + 1) if 10 < cb + sign * k < nyq]

    print("HD vs analog inter-antenna coherence on %d windows of %s (bin=%.0f Hz)\n"
          % (full, args.iq, bin_hz))
    print("%-9s %6s %8s %8s %8s %7s %9s   %-26s %s"
          % ("station", "fMHz", "MSC_car", "MSC_anl", "MSC_HD", "up/lo", "HD/car_dB",
             "HD-band verdict", "content test"))

    hd_energy_n = hd_plausible = hd_contaminated = hd_cleaner = content_confirms = 0
    for s in stations:
        cbin = int(round((s["freq"] - args.rf_center) / bin_hz))
        carr = band_bins(cbin, 0, args.carrier_half_hz, bin_hz, nyq)
        anlg = band_bins(cbin, args.carrier_half_hz, args.analog_half_hz, bin_hz, nyq)
        hd = band_bins(cbin, args.hd_lo_hz, args.hd_hi_hz, bin_hz, nyq)
        hd_u = one_side(cbin, args.hd_lo_hz, args.hd_hi_hz, +1)
        hd_l = one_side(cbin, args.hd_lo_hz, args.hd_hi_hz, -1)
        msc_carr, _ = msc(X0, X1, carr)
        msc_anlg, _ = msc(X0, X1, anlg)
        msc_hd, _ = msc(X0, X1, hd)

        # Contamination guards. Genuine IBOC is a SYMMETRIC dual-sideband OFDM signal that
        # sits ~10-20 dB BELOW its own analog host carrier. A one-sided "HD" band, or one
        # whose power EXCEEDS the station's own carrier, is adjacent-channel leakage from a
        # neighbor at +/-200 kHz -- not this station's HD.
        p_carr, p_u, p_l = band_power(carr), band_power(hd_u), band_power(hd_l)
        sym = (min(p_u, p_l) / max(p_u, p_l)) if max(p_u, p_l) > 0 else 0.0
        hd_car_db = 10 * math.log10((p_u + p_l) / p_carr) if p_carr > 0 else float("nan")

        # Content test: per time-block, does analog-skirt coherence track its modulation energy?
        edges = np.linspace(0, full, args.blocks + 1).astype(int)
        be, bm = [], []
        for i in range(args.blocks):
            sl = slice(edges[i], edges[i + 1])
            if edges[i + 1] - edges[i] < 3 or not anlg:
                continue
            e = float((np.abs(X0[sl][:, anlg]) ** 2).mean())
            m, _ = msc(X0[sl], X1[sl], anlg)
            be.append(math.log10(e + 1e-30)); bm.append(m)
        if len(be) >= 4 and np.std(be) > 0 and np.std(bm) > 0:
            r = float(np.corrcoef(be, bm)[0, 1])
            ctest = "r=%+.2f %s" % (r, "(quiet->worse)" if r > 0.2 else "")
            if r > 0.2:
                content_confirms += 1
        else:
            ctest = "n/a"

        hd_energy = (not math.isnan(msc_hd)) and msc_hd > args.hd_present_msc
        plausible = hd_energy and sym > 0.3 and (not math.isnan(hd_car_db)) and hd_car_db < 0
        if not hd_energy:
            verdict = "no HD energy"
        elif not plausible:
            hd_contaminated += 1
            why = "one-sided" if sym <= 0.3 else "above own carrier"
            verdict = "CONTAMINATED (%s)" % why          # adjacent-channel leakage, not real HD
        else:
            hd_plausible += 1
            if msc_hd > msc_anlg + 0.05:
                verdict = "plausible HD; HD cleaner"; hd_cleaner += 1
            elif msc_anlg > msc_hd + 0.05:
                verdict = "plausible HD; analog cleaner"
            else:
                verdict = "plausible HD; ~tie"
        if hd_energy:
            hd_energy_n += 1
        print("%-9s %6.1f %8.2f %8.2f %8.2f %7.2f %9s   %-26s %s"
              % (s["id"], s["freq"] / 1e6, msc_carr, msc_anlg, msc_hd, sym,
                 ("%+.0f" % hd_car_db) if not math.isnan(hd_car_db) else "nan", verdict, ctest))

    print("\nReading: MSC in [0,1] = how cleanly the two antennas correlate in that band.")
    print("  up/lo = power symmetry of the two HD sidebands (1=symmetric, ~0=one-sided).")
    print("  HD/car_dB = HD-band power vs the station's OWN carrier; real IBOC is NEGATIVE")
    print("  (sidebands below host). Positive or one-sided => adjacent-channel leakage, NOT HD.")
    print("\nSummary: %d/%d stations have HD-band energy (MSC>%.2f); of those, only %d are"
          " PLAUSIBLE IBOC (symmetric AND below own carrier), %d are CONTAMINATED"
          " (adjacent-channel leakage). HD cleaner-than-analog among PLAUSIBLE: %d."
          " Analog content-dependence (quiet->worse): %d/%d."
          % (hd_energy_n, len(stations), args.hd_present_msc, hd_plausible, hd_contaminated,
             hd_cleaner, content_confirms, len(stations)))
    print("NOTE: hd_radio is UNKNOWN in metadata for every station; 'HD-band energy' is a")
    print("spectral-energy test, NOT verified IBOC decoding.")


if __name__ == "__main__":
    main()
