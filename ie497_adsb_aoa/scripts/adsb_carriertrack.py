#!/usr/bin/env python3
"""
adsb_carriertrack.py -- Part 1+2 of the multipass decoder: per-aircraft carrier-frequency tracking
and leakage-safe held-out prediction, on the real Dec-14 2.4 MSPS capture.

Scouting established (see docs): on CLEAN, correlation-aligned strong DF17 frames the per-aircraft
carrier scatter is ~0.1-0.4 kHz (median ~120 Hz) -- the transponder carrier is a rock-stable
fingerprint. Doppler over a pass (~0.2-1 kHz) and oscillator drift (tens Hz/s -> kHz over the window)
therefore sit ABOVE that floor and are trackable. The weak/collided frames are where a PREDICTED
carrier (from the stable history + Doppler) beats the frame's own noisy self-estimate -- which is the
mechanism that later seeds predicted-frequency detection.

This script:
  1. Decodes the window, correlation-aligns each clean DF17 burst, and measures a SHARP per-message
     carrier (full-burst on-sample DTFT). Keeps only clean, re-decodable, high-quality frames.
  2. Builds a per-aircraft Doppler model from the decoded positions (range(t) -> radial velocity ->
     Doppler), using the cached CPR positions.
  3. Evaluates four carrier-PREDICTION regimes with strict leave-one-out (the target frame's own
     carrier/identity is NEVER used to predict it):
        static      : median carrier of the aircraft's OTHER frames
        causal      : EWMA / last-value from PAST frames only
        bidirectional: local linear fit through neighboring PAST+FUTURE frames (target excluded)
        doppler     : intrinsic median of (other frames' carrier - modeled Doppler) + Doppler(t_target)
     Metric: |predicted - measured| on held-out frames. The ~120 Hz clean-frame floor bounds the best
     achievable; static misses the Doppler/drift component, the others can recover part of it.

Honest: this measures prediction on CLEAN frames (where 'measured' is trustworthy). The point is to
quantify how well each regime predicts a frame's carrier WITHOUT using that frame -- the accuracy that
a weak-frame detector would inherit. Genuine weak-frame recovery is a later, separate step.
"""
import argparse, os, sys, pickle
import numpy as np
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adsb_ablation as A
from scipy.signal import resample_poly

GRID = np.arange(-6e5, 6e5, 2e3)


def sharp_carrier(a):
    """Sharp carrier estimate on a correlation-aligned clean burst (on-sample DTFT + fine refine)."""
    e = np.abs(a); m = e > 0.5 * e.max()
    if m.sum() < 8:
        return None
    tt = np.arange(len(a))[m] / A.FS; zz = a[m]
    c = GRID[int(np.argmax(np.abs(np.exp(-2j * np.pi * np.outer(GRID, tt)) @ zz)))]
    g2 = np.arange(c - 2e3, c + 2e3, 20.0)
    return float(g2[int(np.argmax(np.abs(np.exp(-2j * np.pi * np.outer(g2, tt)) @ zz)))])


def clean_frames(iq1, df17):
    """Correlation-aligned, clean, re-decodable DF17 frames -> list of (icao, t_sec, carrier_hz, power)."""
    out = []
    for si, hx in df17:
        lo, hi = si - 900, si + 300
        if lo < 0 or hi > len(iq1):
            continue
        env = np.abs(resample_poly(iq1[lo:hi], A.UP, A.DN))
        ref = A.exp_env(hx)
        corr = np.correlate(env - env.mean(), ref - ref.mean(), "valid")
        p_raw = int(round(lo + int(np.argmax(corr)) / A.UP))
        s = p_raw - A.MARGIN
        if s < 0 or s + 330 > len(iq1):
            continue
        a = iq1[s:s + 330]
        e = np.abs(a)
        if e.max() < 0.05:
            continue
        S = (e[e > 0.5 * e.max()] ** 2).mean()
        if A.bits2hex(A.demod_nc(resample_poly(a, A.UP, A.DN), A.MARGIN * A.UP)) != hx:
            continue                                   # keep only clean (self-consistent) frames
        cf = sharp_carrier(a)
        if cf is None:
            continue
        out.append((hx[2:8], p_raw / A.FS, cf, S))
    return out


def doppler_models(scratch, LAT, LON, F0, C):
    """Per-ICAO Doppler(t) from cached CPR positions: range(t) -> radial velocity -> Doppler Hz."""
    f = os.path.join(scratch, "berserk_cache.pkl")
    if not os.path.exists(f):
        return {}
    d = pickle.load(open(f, "rb"))["msgs"]
    pos = defaultdict(list)
    for m in d:
        if m.get("lat") is not None:
            la, lo, al = m["lat"], m["lon"], m["alt"]
            dN = (la - LAT) * 111320.0
            dE = (lo - LON) * 111320.0 * np.cos(np.radians(LAT))
            dU = al * 0.3048
            rng = np.sqrt(dN * dN + dE * dE + dU * dU)
            pos[m["ic"]].append((m["t"], rng))
    models = {}
    for ic, pr in pos.items():
        if len(pr) < 8:
            continue
        pr = sorted(pr)
        t = np.array([x[0] for x in pr]); r = np.array([x[1] for x in pr])
        # dedupe near-simultaneous CPR positions: two fixes <~0.3 s apart make np.gradient's
        # one-sided edge difference explode (a 0.029 s gap gave a spurious -8866 Hz vs true -600 Hz)
        keep = np.concatenate([[True], np.diff(t) > 0.3])
        t, r = t[keep], r[keep]
        if len(t) < 6:
            continue
        # robust smooth derivative: low-order polynomial range model -> analytic Doppler (no edge spikes)
        deg = min(3, max(1, len(t) // 6))
        cr = np.polyfit(t, r, deg)
        vr = np.polyval(np.polyder(cr), t)
        dopp = np.clip(-F0 / C * vr, -4000.0, 4000.0)      # physical: |v_radial| < ~1100 m/s
        models[ic] = (t, dopp)
    return models


def predict_eval(frames, models):
    """Leave-one-out held-out carrier prediction error (Hz) for the four regimes."""
    by = defaultdict(list)
    for ic, t, cf, S in frames:
        by[ic].append((t, cf, S))
    errs = {k: [] for k in ("static", "causal", "bidir", "doppler")}
    per_ac = {}
    for ic, lst in by.items():
        if len(lst) < 12:
            continue
        lst.sort()
        t = np.array([x[0] for x in lst]); cf = np.array([x[1] for x in lst])
        dmodel = models.get(ic)
        if dmodel is not None:
            dopp_at = np.interp(t, dmodel[0], dmodel[1])      # modeled Doppler at each frame time
        else:
            dopp_at = np.zeros_like(t)
        e = {k: [] for k in errs}
        for i in range(len(t)):
            mask = np.ones(len(t), bool); mask[i] = False     # LEAVE-ONE-OUT: exclude target frame
            # static: median of others
            e["static"].append(abs(np.median(cf[mask]) - cf[i]))
            # causal: EWMA over PAST frames only (exclude target)
            past = cf[:i]
            if len(past):
                w = np.exp(-(t[i] - t[:i]) / 20.0)            # 20 s time constant
                e["causal"].append(abs(np.sum(w * past) / np.sum(w) - cf[i]))
            # bidirectional: local linear fit through nearest neighbors (past+future), target excluded
            order = np.argsort(np.abs(t - t[i]))
            nb = [j for j in order if j != i][:8]
            if len(nb) >= 3:
                p = np.polyfit(t[nb], cf[nb], 1)
                e["bidir"].append(abs(np.polyval(p, t[i]) - cf[i]))
            # doppler: intrinsic (carrier - modeled doppler) median of others, + target doppler
            intrinsic = cf[mask] - dopp_at[mask]
            e["doppler"].append(abs(np.median(intrinsic) + dopp_at[i] - cf[i]))
        for k in errs:
            errs[k].extend(e[k])
        # carrier<->model correlation: real Doppler makes the measured carrier track the model;
        # a flat carrier with a large modeled span is a fit artifact, not Doppler.
        corr = (float(np.corrcoef(cf, dopp_at)[0, 1])
                if (dmodel is not None and np.std(cf) > 1 and np.std(dopp_at) > 1) else 0.0)
        per_ac[ic] = dict(n=len(t), t=t, cf=cf, dopp=dopp_at, corr=corr,
                          span_khz=(cf.max() - cf.min()) / 1e3,
                          dopp_span_khz=(dopp_at.max() - dopp_at.min()) / 1e3 if dmodel is not None else 0.0)
    return errs, per_ac


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True)
    ap.add_argument("--offset-s", type=float, default=0.0)
    ap.add_argument("--dur-s", type=float, default=120.0)
    ap.add_argument("--figdir", default="figures")
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    args = ap.parse_args()
    LAT, LON, F0, C = 41.8825, -87.6441, 1.09e9, 299792458.0

    iq1, n0, nn = A.load_iq(args.rx1, args.offset_s, args.dur_s)
    df17 = A.dump1090_df17(args.rx1, n0, nn, args.scratch)
    print(f"decoded {len(df17)} DF17 in {args.dur_s:.0f} s")
    frames = clean_frames(iq1, df17)
    print(f"clean aligned frames with sharp carrier: {len(frames)}")
    models = doppler_models(args.scratch, LAT, LON, F0, C)
    print(f"Doppler models (aircraft with >=8 positions): {len(models)}")

    errs, per_ac = predict_eval(frames, models)
    print(f"\naircraft with >=12 clean frames (used): {len(per_ac)}")
    print("regime         median_err(Hz)  95th(Hz)   n")
    order = ["static", "causal", "bidir", "doppler"]
    med = {}
    for k in order:
        a = np.array(errs[k]); med[k] = np.median(a)
        print(f"  {k:12s}   {np.median(a):8.0f}     {np.percentile(a,95):8.0f}  {len(a)}")
    print(f"\nclean-frame carrier floor (best possible) ~ 120 Hz")
    print(f"bidirectional vs static: {med['static']-med['bidir']:+.0f} Hz median improvement")
    print(f"doppler vs static:       {med['static']-med['doppler']:+.0f} Hz median improvement")

    # ---- plots: (a) carrier tracks, (b) predicted vs measured, (c) error by method ----
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(15, 4.6))
    big = sorted(per_ac.items(), key=lambda kv: -kv[1]["n"])[:6]
    for ic, info in big:
        ax1.plot(info["t"], info["cf"] / 1e3, ".", ms=3, label=f"{ic} ({info['n']})")
    ax1.set_xlabel("time (s)"); ax1.set_ylabel("carrier offset (kHz)")
    ax1.set_title("(a) per-aircraft carrier tracks (clean frames)", fontsize=10)
    ax1.legend(fontsize=7, ncol=2); ax1.grid(alpha=.3)
    # (b) a REAL-Doppler aircraft: measured carrier must actually track the model (corr-gated),
    # otherwise max-modeled-span can pick a flat-carrier fit artifact. Fall back to plain max.
    cand = [kv for kv in per_ac.items() if kv[1]["corr"] >= 0.5 and kv[1]["dopp_span_khz"] > 0.2]
    ic_d = max(cand or list(per_ac.items()), key=lambda kv: kv[1]["dopp_span_khz"])[0]
    info = per_ac[ic_d]; t = info["t"]; cf = info["cf"]; dopp = info["dopp"]
    base = np.median(cf - dopp)
    ax2.plot(t, cf / 1e3, "o", ms=3, color="#1f77b4", label="measured")
    ax2.axhline(np.median(cf) / 1e3, color="#7f7f7f", ls="--", label="static median")
    ax2.plot(t, (base + dopp) / 1e3, "-", color="#d62728", label="fingerprint + Doppler")
    ax2.set_xlabel("time (s)"); ax2.set_ylabel("carrier offset (kHz)")
    ax2.set_title(f"(b) {ic_d}: Doppler span {info['dopp_span_khz']:.2f} kHz "
                  f"(carrier\u2013model r={info['corr']:+.2f})", fontsize=10)
    ax2.legend(fontsize=8); ax2.grid(alpha=.3)
    # (c) error CDFs
    for k, col in zip(order, ["#7f7f7f", "#2ca02c", "#d62728", "#1f77b4"]):
        a = np.sort(np.array(errs[k]))
        ax3.plot(a, np.linspace(0, 1, len(a)), color=col, label=f"{k} (med {med[k]:.0f} Hz)")
    ax3.set_xlim(0, 2000); ax3.set_xlabel("held-out carrier prediction error (Hz)")
    ax3.set_ylabel("CDF"); ax3.set_title("(c) prediction error by regime (leave-one-out)", fontsize=10)
    ax3.legend(fontsize=8); ax3.grid(alpha=.3)
    fig.suptitle("Per-aircraft carrier tracking & leakage-safe prediction (Dec-14, 2.4 MSPS, clean frames)",
                 fontsize=11, fontweight="bold")
    os.makedirs(args.figdir, exist_ok=True)
    out = os.path.join(args.figdir, "carrier_tracking.png")
    fig.tight_layout(); fig.savefig(out, dpi=130, facecolor="white"); print(f"\nsaved {out}")

    # persist clean-frame carrier histories for the downstream detection/recovery stages
    pickle.dump(dict(frames=frames, models={k: (v[0].tolist(), v[1].tolist()) for k, v in models.items()}),
                open(os.path.join(args.scratch, "carriertrack.pkl"), "wb"))


if __name__ == "__main__":
    main()
