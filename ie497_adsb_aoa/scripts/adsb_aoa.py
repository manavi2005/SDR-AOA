#!/usr/bin/env python3
"""
adsb_aoa.py -- Experiment 2: detect ADS-B preambles in the coherent two-channel
capture, pin the sample rate from the preamble, and measure the per-BURST
inter-channel phase (dphi) = first look at angle-of-arrival on real aircraft.

ADS-B / Mode-S preamble: 0.5 us pulses at 0, 1.0, 3.5, 4.5 us (8 us total),
then 112 us of PPM data. We detect it by correlating the magnitude envelope
with that 4-pulse template, scan candidate sample rates (the one that yields
the most preambles wins), then on each strong burst compute
dphi = arg< X_rx2 . conj(X_rx1) > over the pulse-on samples, with a coherence
gate. Convention matches the FM project (second channel relative to first).

Bearings are RELATIVE / UNCALIBRATED and, at d=0.8318 m & 1090 MHz, spatially
ALIASED (d ~ 6x lambda/2), so we report raw dphi primarily. Read-only.
"""
import argparse
import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.signal import fftconvolve

C = 299792458.0


def load_iq(path, fmt, n, off=0):
    if fmt == "cs8":
        b = np.fromfile(path, dtype=np.int8, count=n * 2, offset=off * 2).astype(np.float32) / 128.0
    else:
        b = (np.fromfile(path, dtype=np.uint8, count=n * 2, offset=off * 2).astype(np.float32) - 127.4) / 128.0
    return b[0::2] + 1j * b[1::2]


def preamble_template(spu):
    """4-pulse ADS-B preamble, zero-mean + unit-norm, at spu samples/us."""
    L = int(round(8 * spu))
    t = np.zeros(L)
    for a, b in [(0, 0.5), (1.0, 1.5), (3.5, 4.0), (4.5, 5.0)]:
        t[int(round(a * spu)):int(round(b * spu))] = 1.0
    t -= t.mean()
    t /= (np.linalg.norm(t) + 1e-9)
    return t


def detect(env, spu, thresh_mad=8.0, minsep_us=120):
    """Return preamble start indices via matched-filter + MAD threshold + NMS."""
    tmpl = preamble_template(spu)
    corr = fftconvolve(env, tmpl[::-1], mode="valid")
    med = np.median(corr)
    mad = np.median(np.abs(corr - med)) + 1e-9
    thr = med + thresh_mad * mad
    minsep = int(round(minsep_us * spu))
    cand = np.where(corr > thr)[0]
    peaks = []
    if len(cand):
        taken = np.zeros(len(corr), bool)
        for k in cand[np.argsort(corr[cand])[::-1]]:
            if not taken[max(0, k - minsep):k + minsep].any():
                peaks.append(k)
                taken[k] = True
    return np.array(sorted(peaks)), corr, thr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True)
    ap.add_argument("--rx2", required=True)
    ap.add_argument("--format", default="cs8", choices=["cs8", "cu8"])
    ap.add_argument("--n", type=int, default=20_000_000)
    ap.add_argument("--offset", type=int, default=60_000_000)
    ap.add_argument("--fs", type=float, default=None, help="Hz; if omitted, scanned")
    ap.add_argument("--center", type=float, default=1090e6)
    ap.add_argument("--d", type=float, default=0.8318)
    ap.add_argument("--coh", type=float, default=0.9, help="per-burst coherence gate")
    ap.add_argument("--figdir", default="figures")
    args = ap.parse_args()

    x0 = load_iq(args.rx1, args.format, args.n, args.offset)   # rx1 file = channel A
    x1 = load_iq(args.rx2, args.format, args.n, args.offset)   # rx2 file = channel B
    nn = min(len(x0), len(x1))
    x0, x1 = x0[:nn], x1[:nn]
    env = np.abs(x0)

    # ---- sample-rate scan (on a subset for speed) ----
    scan_env = env[:min(nn, 4_000_000)]
    cands = [2.0e6, 2.048e6, 2.4e6, 2.56e6, 3.2e6, 4.0e6, 8.0e6] if args.fs is None else [args.fs]
    scan = [(fs, len(detect(scan_env, fs / 1e6)[0])) for fs in cands]
    best_fs = max(scan, key=lambda z: z[1])[0]
    print("rate scan (MSPS -> #preambles in subset):", {f"{f/1e6:g}": c for f, c in scan})
    print(f"best fs = {best_fs/1e6:g} MSPS")
    spu = best_fs / 1e6

    peaks, corr, thr = detect(env, spu)
    dur = nn / best_fs
    print(f"detected {len(peaks)} preambles over {dur:.2f} s  (~{len(peaks)/dur:.0f}/s)")
    if len(peaks) < 5:
        print("  too few preambles -- is the center 1090 MHz / is this ADS-B? stopping before phase.")
        return

    # ---- per-burst inter-channel phase ----
    L = int(round(8 * spu))
    dphis, cohs = [], []
    for p in peaks:
        if p + L > nn:
            continue
        a, b = x0[p:p + L], x1[p:p + L]
        g = np.abs(a)
        m = g > 0.5 * g.max()            # pulse-on samples only
        if m.sum() < 4:
            continue
        cross = np.sum(b[m] * np.conj(a[m]))     # < X_rx2 . conj(X_rx1) >
        coh = np.abs(cross) / np.sqrt(np.sum(np.abs(a[m])**2) * np.sum(np.abs(b[m])**2) + 1e-30)
        dphis.append(np.angle(cross))
        cohs.append(coh)
    dphis, cohs = np.array(dphis), np.array(cohs)
    good = cohs > args.coh
    print(f"per-burst phase: {len(dphis)} bursts measured, {int(good.sum())} with coh>{args.coh}")
    if good.sum():
        dg = np.degrees(dphis[good])
        print(f"  dphi (coh>{args.coh}): median {np.median(dg):+.1f} deg | std {np.std(dg):.1f} deg | "
              f"range [{dg.min():+.0f}, {dg.max():+.0f}] deg")
        lam = C / args.center
        print(f"  (lambda={lam*100:.1f} cm, d/lambda={args.d/lam:.2f} -> aliased; raw dphi reported, bearing ambiguous)")

    # ---- figures ----
    os.makedirs(args.figdir, exist_ok=True)
    pbest = peaks[int(np.argmax(corr[peaks]))]
    span = int(round(10 * spu))
    tt = np.arange(span) / spu
    plt.figure(figsize=(8, 3))
    plt.plot(tt, np.abs(x0[pbest:pbest + span]), label="rx1 |z|")
    plt.plot(tt, np.abs(x1[pbest:pbest + span]), label="rx2 |z|", alpha=0.8)
    for a in (0, 1.0, 3.5, 4.5):
        plt.axvline(a, color="k", ls=":", lw=0.7)
    plt.xlabel("us from preamble"); plt.ylabel("|z|")
    plt.title(f"Detected ADS-B preamble  (fs={best_fs/1e6:g} MSPS)")
    plt.legend(); plt.tight_layout()
    plt.savefig(f"{args.figdir}/exp2_preamble.png", dpi=110); plt.close()

    if good.sum():
        plt.figure(figsize=(6, 3.5))
        plt.hist(np.degrees(dphis[good]), bins=72, color="#3b7dd8")
        plt.xlabel("per-burst inter-channel phase dphi (deg)"); plt.ylabel("# bursts")
        plt.title(f"Per-burst dphi (coh>{args.coh}, {int(good.sum())} bursts)  [RELATIVE/UNCALIBRATED]")
        plt.tight_layout(); plt.savefig(f"{args.figdir}/exp2_dphi_hist.png", dpi=110); plt.close()

    plt.figure(figsize=(6, 3))
    plt.bar([f"{f/1e6:g}" for f, _ in scan], [c for _, c in scan], color="#555")
    plt.xlabel("candidate fs (MSPS)"); plt.ylabel("# preambles (subset)")
    plt.title("Sample-rate scan"); plt.tight_layout()
    plt.savefig(f"{args.figdir}/exp2_ratescan.png", dpi=110); plt.close()
    print(f"figures -> {args.figdir}/exp2_preamble.png, exp2_dphi_hist.png, exp2_ratescan.png")


if __name__ == "__main__":
    main()
