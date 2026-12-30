#!/usr/bin/env python3
"""Measured per-aircraft BEAMFORMING from the coherent two-channel ADS-B IQ.

Associates each decoded DF17 message (precise 12 MHz Beast timestamp) with its
raw two-channel IQ burst, then measures — from the IQ, not from geometry:
  - inter-channel phase (dphi) and coherence |gamma|  (matches the baked `meas`)
  - per-channel signal/noise power -> per-channel SNR and amplitude imbalance
  - the COHERENT COMBINING GAIN of a delay-and-sum beamformer steered to the
    measured phase, vs the better single channel (the real SNR benefit of the
    second antenna).

It does NOT use the ADS-B position to pick a bearing — the phase it reports is
measured straight from the IQ. The az/el beamformer *surface* and its 12-lambda
alias peaks are rendered live in the Explorer from the measured phase + the
self-cal geometry; this script supplies the combining gain, a few example
bursts, and the validation that the pipeline is sound.

Validation battery (emitted to beam.json):
  (1) synthetic positive control: inject a known inter-channel phase at a sweep
      of SNRs (incl. low SNR) -> recovered-phase error and combining gain;
  (2) real-burst reproduction: freshly-extracted dphi vs the stored `meas`;
  (3) low-SNR real behaviour: dphi scatter vs coherence bin.

Bounded reads only (never loads a whole multi-GB file). SC16 interleaved int16.

Example:
  python3 scripts/adsb_beam_response.py --rec dec8 \
      --rx1 .../_rx1.dat --rx2 .../_rx2.dat \
      --beast /tmp/dec8_beast.txt --features /path/features.json
"""
import argparse, json, math, os, sys
import numpy as np

FS = 2.4e6                      # sample rate (Hz) of the Lime SC16 captures
LAM = 299792458.0 / 1090e6


# ---------------------------------------------------------------- IQ + bursts
def load_win(path, s0, n):
    """Read n complex SC16 samples (int16 I/Q interleaved) from complex index s0."""
    if s0 < 0:
        return np.empty(0, np.complex64)
    b = np.fromfile(path, dtype=np.int16, count=n * 2, offset=s0 * 4).astype(np.float32) / 32768.0
    return (b[0::2] + 1j * b[1::2]).astype(np.complex64)


def _burst_region(p):
    """Locate the contiguous burst as a (lo, hi) span from a smoothed power trace,
    plus a boolean noise mask (>=200 samples clear of the burst). Region-based SNR
    is unbiased; a per-sample power threshold is NOT (it collapses the gain at high
    SNR — verified against a synthetic +3 dB control)."""
    k = 16
    ps = np.convolve(p, np.ones(k) / k, mode="same")
    pm = ps.max()
    if pm <= 0:
        return None
    on = np.where(ps > 0.2 * pm)[0]
    if on.size < 20:
        return None
    lo, hi = int(on[0]), int(on[-1]) + 1
    if hi - lo < 20 or hi - lo > len(p) - 40:
        return None
    noise = np.ones(len(p), bool)
    noise[max(0, lo - 200):min(len(p), hi + 200)] = False
    if noise.sum() < 40:
        return None
    return lo, hi, noise


def measure(x1, x2):
    """Measure a two-channel burst (equal-length arrays).

    Phase/coherence are taken on the clean high-power pulse samples; SNR and the
    delay-and-sum combining gain use the contiguous burst region vs a clear noise
    region (region-based => unbiased; validated to recover +3 dB on a synthetic
    equal-channel coherent control). dphi convention matches the stored `meas`
    (arg<conj(x1), x2>). Returns None if no clear burst is present.
    """
    p = np.abs(x1) ** 2 + np.abs(x2) ** 2
    if p.size < 64 or p.max() <= 0:
        return None
    reg = _burst_region(p)
    if reg is None:
        return None
    lo, hi, noise = reg
    span = slice(lo, hi)
    # clean pulse samples inside the burst for phase/coherence
    pin = p[span]; pulse = pin > 0.4 * pin.max()
    if pulse.sum() < 12:
        return None
    s1 = x1[span][pulse]; s2 = x2[span][pulse]
    c = np.sum(np.conj(s1) * s2)                     # arg<conj(x1),x2> = stored convention
    coh = float(np.abs(c) / math.sqrt(float(np.sum(np.abs(s1) ** 2)) * float(np.sum(np.abs(s2) ** 2)) + 1e-30))
    dphi = float(np.angle(c))
    # region-based per-channel SNR
    Pn1 = float(np.mean(np.abs(x1[noise]) ** 2)); Pn2 = float(np.mean(np.abs(x2[noise]) ** 2))
    Ps1 = max(float(np.mean(np.abs(x1[span]) ** 2)) - Pn1, 1e-12)
    Ps2 = max(float(np.mean(np.abs(x2[span]) ** 2)) - Pn2, 1e-12)
    snr1 = Ps1 / max(Pn1, 1e-12); snr2 = Ps2 / max(Pn2, 1e-12)
    # delay-and-sum steered to the measured phase (align ch2 onto ch1), same regions
    th = np.angle(np.sum(s1 * np.conj(s2)))
    y = x1 + x2 * np.exp(1j * th)
    Pyn = float(np.mean(np.abs(y[noise]) ** 2))
    Pys = max(float(np.mean(np.abs(y[span]) ** 2)) - Pyn, 1e-12)
    snr_y = Pys / max(Pyn, 1e-12)
    gain_db = 10.0 * math.log10(snr_y / max(snr1, snr2, 1e-12))
    # maximal-ratio (adaptive) combine bound: SNR-weighted => (snr1+snr2)/best
    mrc_gain_db = 10.0 * math.log10((snr1 + snr2) / max(snr1, snr2, 1e-12))
    return dict(dphi=dphi, coh=coh,
                snr1_db=10 * math.log10(snr1 + 1e-12), snr2_db=10 * math.log10(snr2 + 1e-12),
                imbalance_db=10 * math.log10(Ps2 / Ps1), gain_db=gain_db, mrc_gain_db=mrc_gain_db,
                snr_comb_db=10 * math.log10(snr_y + 1e-12))


def extract_at(rx1, rx2, ts, pad=700, win=1400):
    s0 = int(ts * FS) - pad
    x1 = load_win(rx1, s0, win); x2 = load_win(rx2, s0, win)
    if len(x1) < win or len(x2) < win:
        return None
    return measure(x1, x2)


# ---------------------------------------------------------------- validation
def synth_control(seed=0):
    """Inject a known inter-channel phase at a sweep of SNRs; recover it with the
    SAME `measure()` used on real bursts. Reports phase error + combining gain."""
    rng = np.random.default_rng(seed)
    snrs = [-3, 0, 3, 6, 10, 15, 20]
    L = 240          # ~ADS-B message length in samples at 2.4 MSPS
    out = {"snr_db": [], "dphi_err_deg": [], "gain_db": [], "true_dphi_deg": []}
    for snr_db in snrs:
        errs = []; gains = []
        for _ in range(60):
            phi0 = rng.uniform(-math.pi, math.pi)
            a = (rng.standard_normal(L) + 1j * rng.standard_normal(L)) / math.sqrt(2)  # unit-power signal
            sig_amp = math.sqrt(10 ** (snr_db / 10))
            win = 1400; x1 = (rng.standard_normal(win) + 1j * rng.standard_normal(win)) / math.sqrt(2)
            x2 = (rng.standard_normal(win) + 1j * rng.standard_normal(win)) / math.sqrt(2)
            k = 700
            x1[k:k + L] += sig_amp * a
            x2[k:k + L] += sig_amp * a * np.exp(1j * phi0)
            m = measure(x1, x2)
            if not m:
                continue
            d = np.angle(np.exp(1j * (m["dphi"] - phi0)))
            errs.append(math.degrees(abs(d))); gains.append(m["gain_db"])
        out["snr_db"].append(snr_db)
        out["dphi_err_deg"].append(round(float(np.median(errs)), 2) if errs else None)
        out["gain_db"].append(round(float(np.median(gains)), 2) if gains else None)
    # ideal equal-channel coherent combine -> +3 dB; report the high-SNR value
    return out


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rec", required=True, help="recording id (dec8/dec14) -> static/data/<rec>.json")
    ap.add_argument("--rx1", required=True); ap.add_argument("--rx2", required=True)
    ap.add_argument("--beast", required=True, help="Beast-ASCII dump with precise 12 MHz timestamps")
    ap.add_argument("--features", default=None, help="features.json for the real-burst validation (optional)")
    ap.add_argument("--max-ac", type=int, default=80, help="max aircraft to profile")
    ap.add_argument("--bursts-per-ac", type=int, default=50, help="max bursts/aircraft for gain stats")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    import pyModeS as pms
    here = os.path.dirname(os.path.abspath(__file__))
    studio = os.path.normpath(os.path.join(here, ".."))
    out_path = args.out or os.path.join(studio, "static", "data", f"beam_{args.rec}.json")

    # which aircraft matter: those carried in the recording (have a meas block)
    recj = json.load(open(os.path.join(studio, "static", "data", f"{args.rec}.json")))
    want = {a["icao"].lower() for a in recj["aircraft"] if a.get("meas")}

    print(f"[1/4] indexing DF17 timestamps for {len(want)} aircraft from Beast …", flush=True)
    per = {}
    for line in open(args.beast):
        line = line.strip()
        if not (line.startswith("@") and line.endswith(";")) or len(line) < 14:
            continue
        ts = int(line[1:13], 16) / 12e6; m = line[13:-1]
        try:
            if pms.df(m) not in (17, 18) or pms.crc(m) != 0:
                continue
            ic = pms.icao(m)
        except Exception:
            continue
        if ic and ic.lower() in want:
            per.setdefault(ic.lower(), []).append(ts)

    order = sorted(per, key=lambda k: -len(per[k]))[:args.max_ac]
    print(f"[2/4] extracting bursts from IQ for {len(order)} aircraft …", flush=True)
    ac_out = {}
    showcase = None
    for ic in order:
        ts_list = per[ic]
        step = max(1, len(ts_list) // args.bursts_per_ac)
        gains = []; mrcs = []; cohs = []; imbs = []; snrs = []
        for ts in ts_list[::step][:args.bursts_per_ac]:
            m = extract_at(args.rx1, args.rx2, ts)
            if m and m["coh"] >= 0.3:
                gains.append(m["gain_db"]); mrcs.append(m["mrc_gain_db"]); cohs.append(m["coh"])
                imbs.append(m["imbalance_db"]); snrs.append(max(m["snr1_db"], m["snr2_db"]))
        if len(gains) < 5:
            continue
        ac_out[ic] = {
            "n": len(gains),
            "gain_db": round(float(np.median(gains)), 2),
            "gain_p90_db": round(float(np.percentile(gains, 90)), 2),
            "mrc_gain_db": round(float(np.median(mrcs)), 2),
            "coh": round(float(np.median(cohs)), 3),
            "imbalance_db": round(float(np.median(imbs)), 2),
            "best_snr_db": round(float(np.median(snrs)), 1),
        }

    # ---- example snapshots for the showcase aircraft (richest) ----
    if order:
        ic = order[0]
        ex = []
        for ts in per[ic][:400]:
            s0 = int(ts * FS) - 700
            x1 = load_win(args.rx1, s0, 1400); x2 = load_win(args.rx2, s0, 1400)
            if len(x1) < 1400:
                continue
            m = measure(x1, x2)
            if not m or m["coh"] < 0.85:
                continue
            p = np.abs(x1) ** 2 + np.abs(x2) ** 2; k = int(np.argmax(p))
            lo, hi = max(0, k - 24), min(1400, k + 120)      # around the burst
            idx = np.linspace(lo, hi - 1, 72).astype(int)
            ex.append({"t": round(ts, 2), "dphi_deg": round(math.degrees(m["dphi"]), 1),
                       "coh": round(m["coh"], 3), "gain_db": round(m["gain_db"], 2),
                       "x1": [[round(float(x1[i].real), 4), round(float(x1[i].imag), 4)] for i in idx],
                       "x2": [[round(float(x2[i].real), 4), round(float(x2[i].imag), 4)] for i in idx]})
            if len(ex) >= 3:
                break
        showcase = {"icao": ic, "examples": ex}

    print("[3/4] synthetic positive control (phase recovery vs SNR) …", flush=True)
    synth = synth_control()

    # ---- real-burst reproduction vs stored meas ----
    real_val = None
    if args.features and os.path.exists(args.features):
        F = [r for r in json.load(open(args.features)) if r.get("rec") == args.rec and r.get("dphi") is not None]
        byic = {}
        for r in F:
            byic.setdefault(r["ic"].lower(), []).append(r)
        mine = []; stored = []; cohs = []
        for ic in order[:25]:
            rows = sorted(byic.get(ic, []), key=lambda r: r["t"])
            for ts in per[ic][::max(1, len(per[ic]) // 20)][:20]:
                m = extract_at(args.rx1, args.rx2, ts)
                if not m or m["coh"] < 0.6:
                    continue
                near = min(rows, key=lambda r: abs(r["t"] - ts)) if rows else None
                if near and abs(near["t"] - ts) < 0.25:
                    mine.append(math.degrees(m["dphi"])); stored.append(math.degrees(near["dphi"])); cohs.append(m["coh"])
        if mine:
            d = np.angle(np.exp(1j * np.radians(np.array(mine) - np.array(stored))))
            real_val = {"n": len(mine),
                        "median_abs_deg": round(float(np.degrees(np.median(np.abs(d)))), 1),
                        "rms_deg": round(float(np.degrees(np.sqrt(np.mean(d ** 2)))), 1),
                        "frac_within_20deg": round(float(np.mean(np.abs(np.degrees(d)) < 20)), 3)}

    # ---- low-SNR real behaviour: dphi scatter by coherence bin ----
    lowsnr = None
    if order:
        bins = {"0.3-0.5": [], "0.5-0.7": [], "0.7-0.85": [], "0.85-1.0": []}
        ref = {}  # per-aircraft high-coh reference phase
        for ic in order[:30]:
            vals = []
            for ts in per[ic][::max(1, len(per[ic]) // 30)][:30]:
                m = extract_at(args.rx1, args.rx2, ts)
                if m:
                    vals.append((m["coh"], m["dphi"]))
            if len(vals) < 8:
                continue
            hi = [d for c, d in vals if c >= 0.85]
            if not hi:
                continue
            r0 = np.angle(np.mean(np.exp(1j * np.array(hi))))
            for c, d in vals:
                e = abs(math.degrees(np.angle(np.exp(1j * (d - r0)))))
                k = "0.3-0.5" if c < 0.5 else "0.5-0.7" if c < 0.7 else "0.7-0.85" if c < 0.85 else "0.85-1.0"
                bins[k].append(e)
        lowsnr = {k: (round(float(np.median(v)), 1) if v else None) for k, v in bins.items()}

    gains_all = [a["gain_db"] for a in ac_out.values()]
    imb_all = [abs(a["imbalance_db"]) for a in ac_out.values()]
    bal = [a["gain_db"] for a in ac_out.values() if abs(a["imbalance_db"]) < 2.0]
    mrc_all = [a["mrc_gain_db"] for a in ac_out.values()]
    gain_summary = None
    if gains_all:
        gain_summary = {
            "balanced_median_db": round(float(np.median(bal)), 2) if bal else None,
            "balanced_n": len(bal),
            "imbalance_median_db": round(float(np.median([a["imbalance_db"] for a in ac_out.values()])), 2),
            "corr_gain_vs_imbalance": round(float(np.corrcoef(gains_all, imb_all)[0, 1]), 2) if len(gains_all) > 2 else None,
            "mrc_gain_median_db": round(float(np.median(mrc_all)), 2),
        }
    print(f"[4/4] writing {out_path}", flush=True)
    out = {
        "rec": args.rec, "fs_mhz": FS / 1e6, "n_aircraft": len(ac_out),
        "combining_gain_db_median": round(float(np.median(gains_all)), 2) if gains_all else None,
        "combining_gain_db_p90": round(float(np.percentile(gains_all, 90)), 2) if gains_all else None,
        "gain_summary": gain_summary,
        "per_aircraft": ac_out, "showcase": showcase,
        "validation": {"synthetic": synth, "real_reproduction": real_val, "lowsnr_by_coh": lowsnr},
        "method": ("delay-and-sum coherent combine steered to the measured inter-channel phase; "
                   "gain = 10log10(SNR_combined / SNR_best_single_channel), per burst, median over bursts. "
                   "Phase measured from IQ (not geometry). Validated by synthetic phase injection and by "
                   "reproducing the stored meas phase from freshly-read bursts."),
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    json.dump(out, open(out_path, "w"), separators=(",", ":"))
    print(f"\n✓ {args.rec}: {len(ac_out)} aircraft profiled")
    if gains_all:
        print(f"  combining gain median {out['combining_gain_db_median']} dB (p90 {out['combining_gain_db_p90']} dB)")
    print(f"  synthetic control (high-SNR phase err / gain): "
          f"{synth['dphi_err_deg'][-1]}° / {synth['gain_db'][-1]} dB")
    if real_val:
        print(f"  real reproduction: median|Δ| {real_val['median_abs_deg']}°, {int(100*real_val['frac_within_20deg'])}% within 20° (n={real_val['n']})")
    if lowsnr:
        print(f"  low-SNR dphi scatter by coherence: {lowsnr}")


if __name__ == "__main__":
    main()
