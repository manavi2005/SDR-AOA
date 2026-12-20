#!/usr/bin/env python3
"""
adsb_fpdetect.py -- does a per-aircraft carrier-frequency FINGERPRINT improve candidate DETECTION
beyond what more1090 already does? Ground-truthed, CFAR-fair.

more1090's detector (verified from source, receiver.rs: long_fft_max_search / check_local_maximum /
check_carrier_metric) reduces each time frame to ONE carrier bin = argmax over frequency, gated by
max_value >= threshold * carrier_notched_floor. Consequences we test:
  (A) a blind detector must search the whole frequency axis, so it pays a max-over-bins (CFAR search)
      penalty; a detector that knows an aircraft's carrier looks at ONE bin -> lower threshold at the
      same false-alarm rate -> more sensitive on weak isolated frames.
  (B) if two aircraft overlap in time at different carriers, the single-peak detector keeps only the
      stronger -> the weaker is MASKED; a fingerprint-seeded detector looks at the weaker's known bin.

Metric (mirrors more1090's carrier-power-vs-floor): for a window z, P(f)=|sum_n z[n] e^{-j2pi f n/fs}|^2,
CFAR-normalized Q(f)=P(f)/median_f P(f).
  blind   detector: D_blind = max_f Q(f)   (and the detected carrier = argmax)
  fingerprint det.: D_fp    = Q(f_known)    (single known bin)
Thresholds for blind and fp are each calibrated on NOISE-ONLY windows to the SAME false-alarm rate,
so the comparison is CFAR-fair (not a free lunch from looking at fewer bins).

HONEST SCOPE: this is the DETECTION stage only (finding a frame / its carrier). Decoding a DETECTED
collided victim still needs the bits -- and the collision ablation already showed that requires spatial
nulling, not detection. So (B) FLAGS masked frames; it does not by itself decode interferer-dominated
ones. Time-detection (finding the window) is seeded at the known burst location, as in the other
ablations; the fingerprint's effect is on FREQUENCY detection within the window.
"""
import argparse, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adsb_ablation as A
import pyModeS as pms

FS = A.FS
GRID = np.arange(-6e5, 6e5, 3e3)          # blind frequency search grid (bins)


def carrier_clean(a):
    """Carrier offset of a clean strong burst (on-sample DTFT)."""
    e = np.abs(a); m = e > 0.5 * e.max()
    if m.sum() < 6:
        return 0.0
    tt = np.arange(len(a))[m] / FS; zz = a[m]
    P = np.abs(np.exp(-2j * np.pi * np.outer(GRID, tt)) @ zz)
    c = GRID[int(np.argmax(P))]
    g2 = np.arange(c - 3e3, c + 3e3, 50.0)
    return g2[int(np.argmax(np.abs(np.exp(-2j * np.pi * np.outer(g2, tt)) @ zz)))]


def Qspec(z):
    """CFAR-normalized carrier-power spectrum Q(f) over GRID for a window z."""
    tt = np.arange(len(z)) / FS
    P = np.abs(np.exp(-2j * np.pi * np.outer(GRID, tt)) @ z) ** 2
    return P / (np.median(P) + 1e-12)


def Qat(z, f):
    tt = np.arange(len(z)) / FS
    P = np.abs(np.exp(-2j * np.pi * np.outer(GRID, tt)) @ z) ** 2
    pn = np.median(P) + 1e-12
    k = int(np.argmin(np.abs(GRID - f)))
    return P[k] / pn


def calibrate(nlen, sigma, pfa=1e-3, M=4000, seed=7):
    """Noise-only thresholds for blind (max over grid) and fingerprint (single bin) at matched Pfa."""
    rng = np.random.default_rng(seed)
    db = np.empty(M); dfp = np.empty(M)
    k0 = int(np.argmin(np.abs(GRID - 0.0)))
    tt = np.arange(nlen) / FS
    E = np.exp(-2j * np.pi * np.outer(GRID, tt))
    for i in range(M):
        z = (rng.standard_normal(nlen) + 1j * rng.standard_normal(nlen)) * sigma
        P = np.abs(E @ z) ** 2; P /= (np.median(P) + 1e-12)
        db[i] = P.max(); dfp[i] = P[k0]
    q = 100 * (1 - pfa)
    return np.percentile(db, q), np.percentile(dfp, q)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True); ap.add_argument("--rx2", required=True)
    ap.add_argument("--offset-s", type=float, default=40.0)
    ap.add_argument("--dur-s", type=float, default=25.0)
    ap.add_argument("--n-refs", type=int, default=120)
    ap.add_argument("--figdir", default="figures")
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    args = ap.parse_args()

    iq1, n0, nn = A.load_iq(args.rx1, args.offset_s, args.dur_s)
    iq2, _, _ = A.load_iq(args.rx2, args.offset_s, args.dur_s)
    df17 = A.dump1090_df17(args.rx1, n0, nn, args.scratch)
    refs = A.collect_refs(iq1, iq2, df17, args.n_refs)
    print(f"collected {len(refs)} clean reference bursts")
    fcar = np.array([carrier_clean(a) for a, b, hx, S in refs])
    print(f"carrier-offset fingerprints: spread {fcar.min()/1e3:.0f}..{fcar.max()/1e3:.0f} kHz, "
          f"std {np.std(fcar)/1e3:.0f} kHz")

    nlen = len(refs[0][0])
    TOL = 15e3                      # 'detected at the victim carrier' tolerance
    # CFAR metric Q=P/median(P) is scale-free, so noise thresholds are SNR-independent: calibrate ONCE
    thr_b, thr_fp = calibrate(nlen, 1.0, M=8000)
    print(f"CFAR thresholds @ Pfa=1e-3: blind(max over {len(GRID)} bins) {thr_b:.1f} | fingerprint(1 bin) {thr_fp:.1f}")

    # ---------- Experiment A: weak ISOLATED frame, blind vs fingerprint detection ----------
    snrs = np.arange(-16, 14, 2.0)
    rng = np.random.default_rng(0)
    pb = []; pf = []; pdec = []
    for snr in snrs:
        nb = nf = ndec = 0
        for a, b, hx, S in refs:
            sigma = np.sqrt(S / (2 * 10 ** (snr / 10)))
            f_v = carrier_clean(a)
            z = a + (rng.standard_normal(nlen) + 1j * rng.standard_normal(nlen)) * sigma
            Q = Qspec(z)
            det_f = GRID[int(np.argmax(Q))]
            if Q.max() >= thr_b and abs(det_f - f_v) <= TOL:      # blind: must find victim carrier
                nb += 1
            if Qat(z, f_v) >= thr_fp:                             # fingerprint: look at known bin
                nf += 1
                if A.decode_pair(z)[1] == hx:                     # detected AND decodes (coherent)
                    ndec += 1
        pb.append(nb / len(refs)); pf.append(nf / len(refs)); pdec.append(ndec / len(refs))
        print(f"A  SNR {snr:+5.1f} dB:  blind det {pb[-1]:.2f} | fingerprint det {pf[-1]:.2f} | fp det+decode {pdec[-1]:.2f}")

    def thr50(x, y):
        y = np.array(y)
        for i in range(len(x) - 1):
            if y[i] < 0.5 <= y[i + 1]:
                return x[i] + (0.5 - y[i]) / (y[i + 1] - y[i]) * (x[i + 1] - x[i])
        return float('nan')
    gA = thr50(snrs, pb) - thr50(snrs, pf)
    print(f"A  fingerprint detection gain (50% threshold): {gA:+.1f} dB (recovered CFAR search loss)")

    # ---------- Experiment B: co-temporal MASKING -- victim + strong interferer ----------
    print("\nB  co-temporal masking: victim detection vs carrier separation (interferer +10 dB, full overlap)")
    seps = np.arange(0, 320e3, 40e3)
    rng = np.random.default_rng(1); ISR = 10.0; snr_v = 12.0
    blindB = []; fpB = []
    for sep in seps:
        nb = nf = 0; ntot = 0
        for j, (a, b, hx, S) in enumerate(refs):
            ai, bi, hxi, Si = refs[(j + 41) % len(refs)]
            if hxi[2:8] == hx[2:8]:
                continue
            ntot += 1
            f_v = carrier_clean(a)
            # retune interferer to sit exactly `sep` away from the victim carrier
            f_i_now = carrier_clean(ai)
            ai2 = ai * np.exp(-2j * np.pi * (f_i_now - (f_v + sep)) * np.arange(len(ai)) / FS)
            sigma = np.sqrt(S / (2 * 10 ** (snr_v / 10)))
            alpha = np.sqrt(10 ** (ISR / 10) * S / (Si + 1e-12))
            z = a + alpha * ai2 + (rng.standard_normal(nlen) + 1j * rng.standard_normal(nlen)) * sigma
            Q = Qspec(z); det_f = GRID[int(np.argmax(Q))]
            if Q.max() >= thr_b and abs(det_f - f_v) <= TOL:       # blind finds the VICTIM (vs the interferer)
                nb += 1
            if Qat(z, f_v) >= thr_fp:                              # fingerprint looks at victim bin
                nf += 1
        blindB.append(nb / max(ntot, 1)); fpB.append(nf / max(ntot, 1))
        print(f"B  sep {sep/1e3:5.0f} kHz:  blind finds victim {blindB[-1]:.2f} | fingerprint finds victim {fpB[-1]:.2f}")

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    ax1.plot(snrs, pb, "o-", color="#7f7f7f", label="blind (search all freq)")
    ax1.plot(snrs, pf, "s-", color="#d62728", label="fingerprint (known carrier)")
    ax1.plot(snrs, pdec, "D--", color="#1f77b4", label="fingerprint det + decode")
    ax1.set_xlabel("victim SNR (dB)"); ax1.set_ylabel("detection probability"); ax1.set_ylim(-.02, 1.02)
    ax1.set_title(f"(A) weak isolated frame\nfingerprint detection gain {gA:+.1f} dB (CFAR-fair)", fontsize=10)
    ax1.grid(alpha=.3); ax1.legend(fontsize=8.5, loc="lower right")
    ax2.plot(seps / 1e3, blindB, "o-", color="#7f7f7f", label="blind single-peak (finds victim)")
    ax2.plot(seps / 1e3, fpB, "s-", color="#d62728", label="fingerprint (finds victim)")
    ax2.set_xlabel("victim–interferer carrier separation (kHz)"); ax2.set_ylabel("victim detection prob")
    ax2.set_ylim(-.02, 1.02)
    ax2.set_title("(B) co-temporal masking, interferer +10 dB\nsingle-peak keeps the interferer; fingerprint finds the victim", fontsize=10)
    ax2.grid(alpha=.3); ax2.legend(fontsize=8.5, loc="center right")
    fig.suptitle("Fingerprint-aided ADS-B detection (2.4 MSPS, ground-truth) — CFAR-fair vs a single-peak detector",
                 fontsize=11, fontweight="bold")
    os.makedirs(args.figdir, exist_ok=True)
    out = os.path.join(args.figdir, "fingerprint_detection.png")
    fig.tight_layout(); fig.savefig(out, dpi=130, facecolor="white"); print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
