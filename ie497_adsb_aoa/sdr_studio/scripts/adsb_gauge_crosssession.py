#!/usr/bin/env python3
"""Phase 2 — cross-session gauge analysis: is the Dec-8↔Dec-14 phase-residual
decorrelation caused by independently-fitted calibration, or by genuinely
changing physical phase responses?

Honest test = HELD-OUT cross-session transfer: train a directional phase-residual
map on one session, apply it to the OTHER, measure residual reduction. If the
decorrelation were a gauge artifact, a common gauge/manifold would restore
reproducibility (held-out improvement > 0). If it is genuine, held-out transfer
gives ~0 or negative.

Configs: (1) independent per-session gauge; (2) common fitted ψ + session-specific
offset; (3) joint directional manifold (common gauge). Validated with a POSITIVE
control (a reproducible directional field injected on both sessions → must transfer)
and a NEGATIVE control (independent fields → must not). Aircraft-level bootstrap CI.
Plus an elevation-phase diagnostic for the northward-bias question.

NOTE: cross-session AMPLITUDE correlation is NOT computed here — dec8 amplitude is
absent from features.json (0/17319); it requires IQ re-extraction (flagged, deferred).
Surveyed receiver coordinates are NOT used in any estimator here.

Usage: python3 scripts/adsb_gauge_crosssession.py --features /path/features.json
"""
import argparse, json, math
import numpy as np
from collections import defaultdict

LAM = 299792458 / 1090e6; D = 3.30; K = 2 * math.pi * D / LAM
AZ_BIN, EL_BIN, MINC = 15, 2, 12


def wr(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def fitg(rows, dpk="dp"):
    az = np.radians([r["az"] for r in rows]); el = np.radians([r["el"] for r in rows]); ph = np.array([r[dpk] for r in rows])
    best = None
    for ps in np.arange(0, 360, 2.0):
        rr = ph - K * np.cos(el) * np.cos(az - math.radians(ps))
        off = math.atan2(np.mean(np.sin(rr)), np.mean(np.cos(rr)))
        rms = np.mean(np.array([wr(x) for x in rr - off]) ** 2)
        if best is None or rms < best[2]:
            best = (ps % 360, off, rms)
    return best[0], best[1]


def res(rows, ps, off, dpk="dp"):
    az = np.radians([r["az"] for r in rows]); el = np.radians([r["el"] for r in rows]); ph = np.array([r[dpk] for r in rows])
    return np.array([wr(x) for x in (ph - K * np.cos(el) * np.cos(az - math.radians(ps)) - off)])


def dmap(rows, r_rad):
    cp = defaultdict(list)
    for i, row in enumerate(rows):
        cp[(int(row["az"] // AZ_BIN), int(row["el"] // EL_BIN))].append(r_rad[i])
    return {c: math.atan2(np.mean(np.sin(v)), np.mean(np.cos(v))) for c, v in cp.items() if len(v) >= MINC}


def apply_map(rows, r_rad, m):
    out = r_rad.copy()
    for i, row in enumerate(rows):
        c = (int(row["az"] // AZ_BIN), int(row["el"] // EL_BIN))
        if c in m:
            out[i] = wr(r_rad[i] - m[c])
    return out


def rms_deg(x):
    return math.degrees(math.sqrt(np.mean(np.array(x) ** 2)))


def held_out(A, B, mode, dpk="dp"):
    if mode == "independent":
        pA, pB = fitg(A, dpk), fitg(B, dpk)
    elif mode == "common_off":
        p = fitg(A + B, dpk); pA = (p[0], fitg(A, dpk)[1]); pB = (p[0], fitg(B, dpk)[1])
    else:
        p = fitg(A + B, dpk); pA = pB = p
    rA, rB = res(A, *pA, dpk=dpk), res(B, *pB, dpk=dpk)
    m = dmap(A, rA)
    mB = dmap(B, rB); common = sorted(set(m) & set(mB))
    cc = np.corrcoef([m[c] for c in common], [mB[c] for c in common])[0, 1] if len(common) > 3 else float("nan")
    return rms_deg(rB), rms_deg(apply_map(B, rB, m)), len(common), cc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--features", required=True); ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args(); rng = np.random.default_rng(args.seed)
    by = {"dec8": [], "dec14": []}
    for r in json.load(open(args.features)):
        if r["rec"] in by:
            by[r["rec"]].append(dict(az=r["az"], el=r["el"], dp=r["dphi"], ic=r["ic"]))

    print("CONFIG comparison — held-out cross-session phase (train dec8 → test dec14):")
    print(f"  {'config':24} raw   corrected  Δimprove  cells  cell-corr")
    for mode, name in [("independent", "independent gauges"), ("common_off", "common ψ + sess offset"), ("joint", "joint manifold")]:
        raw, corr, nc, cc = held_out(by["dec8"], by["dec14"], mode)
        print(f"  {name:24} {raw:4.0f}°  {corr:5.0f}°   {raw-corr:+6.1f}°  {nc:4d}   {cc:+.2f}")

    # controls
    cells_all = set((int(r["az"] // AZ_BIN), int(r["el"] // EL_BIN)) for r in by["dec8"] + by["dec14"])
    field = {c: rng.uniform(-math.pi / 2, math.pi / 2) for c in cells_all}
    field2 = {c: rng.uniform(-math.pi / 2, math.pi / 2) for c in cells_all}

    def inject(rows, fld):
        return [dict(row, dp=wr(K * math.cos(math.radians(row["el"])) * math.cos(math.radians(row["az"] - 100)) + 0.3
                                 + fld.get((int(row["az"] // AZ_BIN), int(row["el"] // EL_BIN)), 0.0)
                                 + rng.normal(0, math.radians(30)))) for row in rows]
    print("\nCONTROLS (joint manifold, dec8→dec14):")
    raw, corr, _, cc = held_out(inject(by["dec8"], field), inject(by["dec14"], field), "joint")
    print(f"  POSITIVE (shared field):  Δ {raw-corr:+.1f}°  cell-corr {cc:+.2f}  (expect large +, corr→1)")
    raw, corr, _, cc = held_out(inject(by["dec8"], field), inject(by["dec14"], field2), "joint")
    print(f"  NEGATIVE (indep fields):  Δ {raw-corr:+.1f}°  cell-corr {cc:+.2f}  (expect ~0)")

    # aircraft-level bootstrap on the real held-out improvement (joint manifold)
    icB = defaultdict(list)
    for r in by["dec14"]:
        icB[r["ic"]].append(r)
    ics = list(icB); p = fitg(by["dec8"] + by["dec14"]); m8 = dmap(by["dec8"], res(by["dec8"], *p))
    imps = []
    for _ in range(300):
        samp = []
        for ic in rng.choice(ics, len(ics), replace=True):
            samp += icB[ic]
        rB = res(samp, *p); imps.append(rms_deg(rB) - rms_deg(apply_map(samp, rB, m8)))
    imps = np.array(imps)
    print(f"\nBOOTSTRAP real held-out improvement: median {np.median(imps):+.1f}°  95% CI [{np.percentile(imps,2.5):+.1f}, {np.percentile(imps,97.5):+.1f}]°")

    print("\nELEVATION-PHASE diagnostic (residual vs el slope, joint gauge):")
    for s in ("dec8", "dec14"):
        r = res(by[s], *p); el = np.array([row["el"] for row in by[s]])
        print(f"  {s}: slope {np.polyfit(el, np.degrees(r), 1)[0]:+.2f}°/°el  (el {el.min():.1f}–{el.max():.1f}°)")
    print("\nVERDICT: if real held-out Δ≈0 with CI incl. 0 while POSITIVE control improves strongly,")
    print("the cross-session phase decorrelation is GENUINE (physical), not a gauge artifact.")


if __name__ == "__main__":
    main()
