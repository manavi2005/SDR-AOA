#!/usr/bin/env python3
"""Dynamic (temporal) ambiguity resolution on REAL ADS-B interferometry data.

Tests the campaign's #1 hypothesis (proposal: "track how the 12λ ambiguity cones
evolve as the aircraft moves; multi-observable temporal inference -> 98% cone ID").

We test on real per-message measured inter-channel phase (features.json; dphi, az,
el per DF17) whether temporal continuity lets us (a) recover each aircraft's
bearing-RATE and (b) resolve the ABSOLUTE 12λ cone — WITHOUT using the ADS-B
position (az/el are used only as held-out ground truth for scoring).

Estimator: a wrapped maximum-likelihood smooth-phase tracker — maximize the
coherent sum |Σ exp(i(φ_meas − Φ_model(t)))| over a smooth model
Φ_model(tn) = a + b·tn + c·tn² (bearing rate b + curvature c; a = circular mean).
This is the honest "better estimator" vs naive greedy unwrap (which cycle-slips
at this noise). Compared against synthetic-noise controls and two nulls
(shuffled-phase, cross-aircraft).

Result (dec8, see DYNAMIC_INFERENCE.md): bearing-RATE is partially recoverable on
real data (rate r≈0.54, >> nulls 0.09/0.00), even through ~95° per-message phase
noise — but ABSOLUTE phase RMS ≈ the shuffle null, so the absolute cone is NOT
resolved. the proposal's 98% absolute identification is simulation-only (needs ≲40°
noise) and is NOT reproduced on real data.

Usage: python3 scripts/adsb_dynamic_ambiguity.py --features /path/features.json [--rec dec8]
"""
import argparse, json, math
import numpy as np
from collections import defaultdict

BGRID = np.arange(-720, 721, 15)     # bearing-rate grid (deg phase over the track)
CGRID = np.arange(-720, 721, 30)     # curvature grid


def wrap(x):
    return (x + 180) % 360 - 180


def wml_track(tn, phem_deg):
    """Wrapped-ML smooth phase: maximize coherent sum over (b, c); a = circular mean."""
    ph = np.radians(phem_deg); best = None
    for b in BGRID:
        bt = b * tn
        for c in CGRID:
            s = abs(np.sum(np.exp(1j * (ph - np.radians(bt + c * tn * tn)))))
            if best is None or s > best[0]:
                best = (s, b, c)
    _, b, c = best
    model = b * tn + c * tn * tn
    a = math.degrees(np.angle(np.sum(np.exp(1j * np.radians(phem_deg - model)))))
    return a + model


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--features", required=True)
    ap.add_argument("--rec", default="dec8")
    ap.add_argument("--selfcal", default=None, help="recording json with selfcal (default tools/.../<rec>.json)")
    ap.add_argument("--min-msgs", type=int, default=30)
    ap.add_argument("--max-ac", type=int, default=60)
    ap.add_argument("--seed", type=int, default=2)
    args = ap.parse_args()
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    scj = args.selfcal or os.path.join(here, "..", "static", "data", f"{args.rec}.json")
    sc = json.load(open(scj))["selfcal"]
    psi, off, K = sc["baseline_az_deg"], sc["offset_deg"], 360 * sc["D_lam"]
    rng = np.random.default_rng(args.seed)

    def Ptrue(az, el):
        return K * math.cos(math.radians(el)) * math.cos(math.radians(az - psi)) + off

    by = defaultdict(list)
    for r in json.load(open(args.features)):
        if r["rec"] == args.rec:
            by[r["ic"]].append(r)
    acts = [sorted(v, key=lambda r: r["t"]) for v in by.values() if len(v) >= args.min_msgs][:args.max_ac]
    print(f"{args.rec}: {len(acts)} aircraft with >= {args.min_msgs} msgs\n")

    def phem_of(v):
        return np.array([(r["dphi"] * 180 / math.pi if abs(r["dphi"]) < 7 else r["dphi"]) for r in v])

    def run(noise=None, shuffle=False):
        rms_l, rate_l, recs = [], [], []
        for v in acts:
            t = np.array([r["t"] for r in v]); tn = (t - t[0]) / max(t[-1] - t[0], 1e-9)
            Pt = np.array([Ptrue(r["az"], r["el"]) for r in v])
            phem = np.array([wrap(p + rng.normal(0, noise)) for p in Pt]) if noise is not None else phem_of(v)
            if shuffle:
                phem = rng.permutation(phem)
            Phr = wml_track(tn, phem)
            rms = math.sqrt(np.mean((Phr + np.mean(Pt - Phr) - Pt) ** 2))
            dPr, dPt = np.diff(Phr), np.diff(Pt)
            cc = np.corrcoef(dPr, dPt)[0, 1] if np.std(dPr) > 1e-6 and np.std(dPt) > 1e-6 else 0.0
            rms_l.append(rms); rate_l.append(cc); recs.append((dPr, dPt, tn))
        return np.array(rms_l), np.array(rate_l), recs

    print("SYNTHETIC controls (recover smooth phase through injected noise):")
    for sig in (10, 40, 80, 95):
        rms, rate, _ = run(noise=sig)
        print(f"  σ={sig:3d}°  track-RMS med {np.median(rms):5.0f}°  rate-r med {np.median(rate):+.2f}  tracked<90° {100*np.mean(rms<90):3.0f}%")

    rms, rate, recs = run()
    print(f"\nREAL measured:  track-RMS med {np.median(rms):.0f}°  rate-r med {np.median(rate):+.2f}  "
          f"tracked<90° {100*np.mean(rms<90):.0f}%  frac rate-r>0.5 {100*np.mean(rate>0.5):.0f}%")

    # nulls
    _, rate_sh, _ = run(shuffle=True)
    cross = []
    for i, (dPr, dPt, tn) in enumerate(recs):
        other = recs[(i + 7) % len(recs)][1]; n = min(len(dPr), len(other))
        if n > 5 and np.std(dPr[:n]) > 1e-6 and np.std(other[:n]) > 1e-6:
            cross.append(np.corrcoef(dPr[:n], other[:n])[0, 1])
    print(f"NULL shuffled-phase:  rate-r med {np.median(rate_sh):+.2f}")
    print(f"NULL cross-aircraft:  rate-r med {np.median(cross):+.2f}")
    verdict = (np.median(rate) > 0.25 and np.median(rate) > np.median(rate_sh) + 0.2 and np.median(rate) > np.median(cross) + 0.2)
    print(f"\nVERDICT: bearing-rate recovery is {'REAL (real >> nulls)' if verdict else 'NOT above null'}; "
          f"absolute cone {'resolved' if np.median(rms) < 120 else 'NOT resolved (12λ wall holds)'}.")


if __name__ == "__main__":
    main()
