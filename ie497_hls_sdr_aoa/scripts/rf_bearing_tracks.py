#!/usr/bin/env python3
"""
rf_bearing_tracks.py -- the TIME axis of the RF direction panorama. For each strong carrier,
stream the WHOLE capture and track, versus time, its (a) band power, (b) inter-channel phase
= RELATIVE bearing, and (c) inter-channel coherence |rho|. This turns the static panorama into
"the RF direction map AND how it moves over the capture."

WHY THIS IS A TWO-ANTENNA RESULT
--------------------------------
Amplitude-vs-time is visible to a single antenna. A bearing that drifts while power stays FLAT
is invisible to one antenna and shows up only in the inter-channel phase -- exactly what the
second coherent channel buys. The capture is NOT globally stationary: strong carriers stay
phase-pinned (array/clock stable), but some carriers wander in bearing at flat power, and at
least one deep-fades quasi-periodically with coherence collapsing in lockstep (candidate
co-channel beat / fading) -- a feature only the 2-channel coherence reveals.

COMMON-MODE TEST (per-emitter vs instrument)
--------------------------------------------
Any shared LO/ADC/cable drift appears identically on every carrier's inter-channel phase.
Referencing each carrier's dphi to a stable reference carrier removes that common mode; residual
per-carrier phase motion is then genuinely per-EMITTER / per-path, not an instrument artifact.

HONESTY
-------
One capture: the T time points are from one continuous recording -> within-capture evolution,
not independent replicates. Phase/bearing are RELATIVE and UNCALIBRATED (unknown array azimuth
and receiver location). fs ~ 12.53 MHz is PROVISIONAL (pilot-pinned; 5 MHz refuted) and is used
only to label the time axis and map dphi->bearing; the findings are bin-based. Station IDs are
PROVISIONAL. Whether a per-carrier drift's CAUSE is propagation vs residual analog drift cannot
be fully separated from one capture.

Read-only. Seeks + bounded np.fromfile per time position (never loads the 10 GB file whole).
numpy (+ matplotlib) only.
"""
import argparse
import csv
import math
import os
import sys

import numpy as np

C = 299_792_458.0
BYTES_PER_FRAME = 16   # 2 x complex64 (rx0, rx1)


def load_targets_from_csv(path, top, min_msc):
    """Read the panorama sidecar CSV; keep the top-N coherent carriers."""
    rows = []
    with open(path) as fh:
        for r in csv.DictReader(fh):
            try:
                msc = float(r["msc"])
                if msc < min_msc:
                    continue
                rows.append(dict(freq=float(r["freq_mhz_provisional"]) * 1e6,
                                 call=r.get("callsign_provisional", "") or "",
                                 msc=msc, pdb=float(r["power_db"])))
            except (KeyError, ValueError):
                continue
    rows.sort(key=lambda d: (-d["msc"], -d["pdb"]))
    return rows[:top]


def load_all_from_csv(path):
    rows = []
    if not path or not os.path.exists(path):
        return rows
    with open(path) as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append((float(r["freq_mhz_provisional"]) * 1e6,
                             r.get("callsign_provisional", "") or ""))
            except (KeyError, ValueError):
                continue
    return rows


def nearest_callsign(catalog, freq_hz, tol_hz=120e3):
    best, bestd = "", tol_hz
    for f, call in catalog:
        if abs(f - freq_hz) <= bestd:
            best, bestd = call, abs(f - freq_hz)
    return best


def freq_to_bin(freq_hz, center, fs, nfft):
    """Unshifted FFT bin index (0..nfft-1) nearest to an absolute frequency."""
    k = int(round((freq_hz - center) / (fs / nfft))) % nfft
    return k


def core_bins(cb, nfft, half):
    return np.array([(cb + k) % nfft for k in range(-half, half + 1)
                     if 10 < (cb + k) % nfft < nfft - 10])


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iq", required=True)
    ap.add_argument("--fs", type=float, default=12.53e6, help="PROVISIONAL ~12.53 MHz")
    ap.add_argument("--center", type=float, default=95.5e6)
    ap.add_argument("--spacing", type=float, default=0.8318)
    ap.add_argument("--nfft", type=int, default=8192)
    ap.add_argument("--positions", type=int, default=60, help="time points across the whole file")
    ap.add_argument("--win-per-chunk", type=int, default=300, help="FFT windows averaged per time point")
    ap.add_argument("--band-khz", type=float, default=25.0, help="+/- half-width of the carrier core")
    ap.add_argument("--from-csv", default=None, help="panorama sidecar CSV to pick carriers from")
    ap.add_argument("--freqs", default=None, help="explicit comma-separated MHz list (overrides --from-csv)")
    ap.add_argument("--top", type=int, default=6, help="how many carriers to track from the CSV")
    ap.add_argument("--min-msc", type=float, default=0.8, help="phase is only meaningful where coherent")
    ap.add_argument("--ref", default=None, help="callsign/MHz of the common-mode reference (default: most coherent)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    N, fs, fc, d = args.nfft, args.fs, args.center, args.spacing
    size = os.path.getsize(args.iq)
    pairs = size // BYTES_PER_FRAME
    dur = pairs / fs
    chunk_pairs = args.win_per_chunk * N

    # ---- choose carriers ----
    if args.freqs:
        catalog = load_all_from_csv(args.from_csv) if args.from_csv else []
        tgt = []
        for v in args.freqs.split(","):
            fhz = float(v) * 1e6
            call = nearest_callsign(catalog, fhz)
            tgt.append(dict(freq=fhz, call=call, msc=float("nan"), pdb=float("nan")))
    elif args.from_csv:
        tgt = load_targets_from_csv(args.from_csv, args.top, args.min_msc)
    else:
        sys.exit("need --from-csv (panorama sidecar) or --freqs")
    if not tgt:
        sys.exit("no carriers selected (try a lower --min-msc)")
    for t in tgt:
        t["cb"] = freq_to_bin(t["freq"], fc, fs, N)
        t["label"] = f"{t['call'] or '?'}@{t['freq']/1e6:.1f}"
    half = int(round(args.band_khz * 1e3 / (fs / N)))
    tb = [(t, core_bins(t["cb"], N, half)) for t in tgt]

    print(f"{os.path.basename(args.iq)}: {pairs:,} samp/ch (~{dur:.1f} s @ fs={fs/1e6:g} MHz PROVISIONAL)")
    print(f"tracking {len(tb)} carriers over {args.positions} time points, "
          f"+/-{args.band_khz:g} kHz core, {args.win_per_chunk} win/point\n"
          f"  " + ", ".join(t["label"] for t, _ in tb) + "\n")

    win = np.hanning(N)
    pos = np.linspace(0, pairs - chunk_pairs, args.positions).astype(np.int64)
    tsec = pos / fs
    P = np.full((len(tb), args.positions), np.nan)
    D = np.full((len(tb), args.positions), np.nan)
    R = np.full((len(tb), args.positions), np.nan)

    with open(args.iq, "rb") as f:
        for ti, s0 in enumerate(pos):
            f.seek(int(s0) * BYTES_PER_FRAME)
            c = np.fromfile(f, dtype=np.complex64, count=chunk_pairs * 2)
            m = c.size // (2 * N)
            if m < 10:
                continue
            c = c[: m * 2 * N].reshape(m, 2 * N)
            X0 = np.fft.fft(c[:, 0::2] * win, axis=1)
            X1 = np.fft.fft(c[:, 1::2] * win, axis=1)
            for i, (t, b) in enumerate(tb):
                x0, x1 = X0[:, b], X1[:, b]
                s01 = (x1 * np.conj(x0)).sum()
                s00 = (np.abs(x0) ** 2).sum()
                s11 = (np.abs(x1) ** 2).sum()
                P[i, ti] = 10 * np.log10((s00 + s11) / (m * len(b)) + 1e-30)
                D[i, ti] = np.angle(s01)
                R[i, ti] = np.abs(s01) / math.sqrt(s00 * s11 + 1e-30)
            if ti % 10 == 0:
                print(f"  t={tsec[ti]:5.1f}s  ({ti + 1}/{args.positions})")

    Prel = P - np.nanmean(P, axis=1, keepdims=True)

    # dphi -> relative bearing (deg); fs-robust direction, center only labels the nominal freq
    def dphi_to_bearing(dphi, freq):
        x = dphi * (C / freq) / (2 * math.pi * d)
        return np.degrees(np.arcsin(np.clip(x, -1, 1)))

    # ---- classify ----
    print("\n--- TEMPORAL CLASSIFICATION (full capture) ---")
    print(f"{'carrier':16s} {'rho_med':>7s} {'P_range_dB':>10s} {'bearing_range_deg(hi-rho)':>26s} {'class':>18s}")
    classes = {}
    for i, (t, _) in enumerate(tb):
        r = R[i]
        rmed = float(np.nanmedian(r))
        prng = float(np.nanmax(Prel[i]) - np.nanmin(Prel[i]))
        hi = r > 0.7
        brg = dphi_to_bearing(np.unwrap(D[i]), t["freq"])
        brng = float(np.nanmax(brg[hi]) - np.nanmin(brg[hi])) if hi.sum() > 2 else float("nan")
        collapse = float((r < 0.6).mean())
        if collapse > 0.10:
            cl = "FADING (rho-collapse)"     # coherence repeatedly drops -> real fading/co-channel
        elif brng > 12:
            cl = "coherent-wander"           # bearing moves while staying coherent
        elif prng > 6:
            cl = "power-variable"            # power wobbles but phase stays pinned
        else:
            cl = "pinned/stationary"
        classes[t["label"]] = cl
        print(f"{t['label']:16s} {rmed:7.2f} {prng:10.1f} {brng:26.1f} {cl:>18s}")

    # ---- common-mode reference: most coherent & most power-stable carrier ----
    if args.ref:
        ref = next((i for i, (t, _) in enumerate(tb)
                    if args.ref.lower() in t["label"].lower()), None)
        if ref is None:
            sys.exit(f"--ref {args.ref} not among tracked carriers")
    else:
        score = [np.nanmedian(R[i]) - 0.05 * (np.nanmax(Prel[i]) - np.nanmin(Prel[i]))
                 for i in range(len(tb))]
        ref = int(np.nanargmax(score))
    refname = tb[ref][0]["label"]
    Dref = np.unwrap(D - D[ref][None, :], axis=1)
    early, late = tsec < dur * 0.34, tsec >= dur * 0.38
    print(f"\ncommon-mode reference = {refname} (removes shared instrumental drift)")
    print(f"{'carrier':16s} {'resid_range_deg':>15s} {'early_std':>9s} {'late_std':>9s} {'shift_deg':>9s}")
    for i, (t, _) in enumerate(tb):
        if i == ref:
            continue
        g = R[i] > 0.6
        dr = np.degrees(Dref[i])
        rng = float(np.nanmax(dr[g]) - np.nanmin(dr[g])) if g.sum() > 2 else float("nan")
        es = float(np.nanstd(dr[early & g])) if (early & g).sum() > 1 else float("nan")
        ls = float(np.nanstd(dr[late & g])) if (late & g).sum() > 1 else float("nan")
        shift = (float(np.nanmean(dr[late & g]) - np.nanmean(dr[early & g]))
                 if (early & g).any() and (late & g).any() else float("nan"))
        print(f"{t['label']:16s} {rng:15.1f} {es:9.1f} {ls:9.1f} {shift:+9.1f}")
    print("  (residual motion after removing the reference is per-EMITTER, not one instrument drift)")

    render(tsec, Prel, D, R, tb, classes, args, dur, dphi_to_bearing)


def render(tsec, Prel, D, R, tb, classes, args, dur, dphi_to_bearing):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(3, 1, figsize=(11, 9.5), sharex=True)
    col = plt.cm.viridis(np.linspace(0, 0.85, len(tb)))
    for i, (t, _) in enumerate(tb):
        lab = f"{t['label']} [{classes[t['label']]}]"
        ax[0].plot(tsec, Prel[i], "-", color=col[i], lw=1.3, label=lab)
        brg = dphi_to_bearing(np.unwrap(D[i]), t["freq"])
        brg = brg - brg[np.nanargmax(R[i])]           # reference to the most-coherent time
        hi = R[i] > 0.6
        ax[1].plot(tsec, np.where(hi, brg, np.nan), "-", color=col[i], lw=1.4)
        ax[1].plot(tsec[~hi], brg[~hi], ".", color=col[i], ms=3, alpha=0.4)
        ax[2].plot(tsec, R[i], "-", color=col[i], lw=1.3)
    ax[0].set_ylabel("power rel. own mean (dB)")
    ax[0].axhspan(-1, 1, color="gray", alpha=0.12)
    ax[0].legend(fontsize=7.5, ncol=2, loc="upper center")
    ax[0].grid(alpha=0.3)
    ax[0].set_title(
        f"RF DIRECTION PANORAMA -- how it moves over time  (~{dur:.0f}s, fs PROVISIONAL "
        f"{args.fs/1e6:.2f} MHz, +/-{args.band_khz:g} kHz core)\n"
        "relative bearing is UNCALIBRATED; dotted = low coherence (phase untrustworthy)")
    ax[1].set_ylabel("relative bearing\n(deg, vs peak-coherence time)")
    ax[1].axhspan(-5, 5, color="gray", alpha=0.12)
    ax[1].set_ylim(-50, 50)   # low-coherence points can fly off-scale; phase there is untrustworthy anyway
    ax[1].grid(alpha=0.3)
    ax[2].set_ylabel("coherence |rho|")
    ax[2].set_xlabel("time into capture (s)")
    ax[2].axhline(0.6, color="r", ls="--", lw=0.8, alpha=0.6)
    ax[2].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(args.out, dpi=135)
    print(f"\nsaved tracks: {args.out}")


if __name__ == "__main__":
    main()
