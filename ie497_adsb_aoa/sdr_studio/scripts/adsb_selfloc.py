#!/usr/bin/env python3
"""Phase 3 — blind receiver self-localization from ADS-B interferometry.

Estimate the receiver (lat,lon) from aircraft positions + measured inter-channel
phase by minimizing the wrapped phase residual over (rx-lat, rx-lon, ψ, offset).
Surveyed receiver is used ONLY for evaluation; a non-truth init region is used.

Experiments:
  1. Synthetic reproduction: true geometry + injected phase noise → localization error
     vs noise (tests the proposal's ~4 m claim).
  2. Real data (dec8, dec14): blind localization error, E/N bias, cross-session agreement.
  3. Semiparametric directional nuisance g(az,el) profiled during the fit — tested both
     in-sample and (decisively) HELD-OUT across aircraft, to separate genuine improvement
     from same-data fitting artifact.
  4. Convergence across non-truth initializations.

Phase model: φ_pred = K·cos(el)·cos(az−ψ)+offset, K=2πD/λ, D=3.30 m. az,el recomputed
from the candidate receiver + each aircraft's lat/lon/alt. Wrapped (circular) objective
throughout — NOT ordinary least squares.

Usage: python3 scripts/adsb_selfloc.py --features /path/features.json [--rec dec8]
"""
import argparse, json, math
import numpy as np

LAM = 299792458 / 1090e6; D = 3.30; K = 2 * math.pi * D / LAM
RX_TRUE = (41.88279, -87.64671); RXALT = 276.0
COSL = math.cos(math.radians(RX_TRUE[0]))


def wr(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def load(feat, rec, cap=1300):
    v = [r for r in feat if r["rec"] == rec and r.get("dphi") is not None]
    v = v[::max(1, len(v) // cap)]
    return (np.array([r["lat"] for r in v]), np.array([r["lon"] for r in v]),
            np.array([r["alt"] * 0.3048 for r in v]), np.array([r["dphi"] for r in v]),
            np.array([r["ic"] for r in v]))


def azel(rlat, rlon, lat, lon, alt):
    E = (lon - rlon) * 111320 * math.cos(math.radians(rlat)); N = (lat - rlat) * 110540
    gr = np.hypot(E, N)
    return np.degrees(np.arctan2(E, N)), np.degrees(np.arctan2(alt - RXALT, gr))


def score(az, el, dp, mask=None, gfit=None, geval=None):
    """Wrapped residual variance; optional directional nuisance g(az,el) profiled on gfit
    mask and evaluated on geval mask (for held-out)."""
    ce = np.cos(np.radians(el)); best = None
    for ps in np.arange(0, 360, 3.0):
        r = dp - K * ce * np.cos(np.radians(az - ps))
        fm = gfit if gfit is not None else slice(None)
        off = math.atan2(np.mean(np.sin(r[fm])), np.mean(np.cos(r[fm])))
        res = wr(r - off)
        if gfit is not None:
            cell = (np.floor(az / 15).astype(int) * 100 + np.floor(el / 2).astype(int))
            res2 = res.copy()
            for c in np.unique(cell):
                ia = (cell == c) & gfit; ie = (cell == c) & geval
                if ia.sum() >= 6 and ie.sum() > 0:
                    g = math.atan2(np.mean(np.sin(res[ia])), np.mean(np.cos(res[ia])))
                    res2[ie] = wr(res[ie] - g)
            res = res2
        ev = geval if geval is not None else (mask if mask is not None else slice(None))
        v = np.mean(res[ev] ** 2)
        if best is None or v < best: best = v
    return best


def localize(lat, lon, alt, dp, scorer, init=(41.86, -87.62), box=0.14, n=22, refine=2):
    c = list(init); best = None
    for _ in range(refine + 1):
        for dla in np.linspace(-box / 2, box / 2, n):
            for dlo in np.linspace(-box / 2, box / 2, n):
                v = scorer(c[0] + dla, c[1] + dlo)
                if best is None or v < best[0]: best = (v, c[0] + dla, c[1] + dlo)
        c = [best[1], best[2]]; box /= 6
    return best[1], best[2]


def err_m(rlat, rlon):
    E = (rlon - RX_TRUE[1]) * 111320 * COSL; N = (rlat - RX_TRUE[0]) * 110540
    return math.hypot(E, N), E, N


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--features", required=True); ap.add_argument("--rec", default="dec8")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(); rng = np.random.default_rng(args.seed)
    feat = json.load(open(args.features))
    la, lo, al, dp, ic = load(feat, args.rec)
    azT, elT = azel(*RX_TRUE, la, lo, al)
    # gauge at truth (for synthetic)
    def gf(az, el, d):
        ce = np.cos(np.radians(el)); best = None
        for ps in np.arange(0, 360, 3.0):
            r = d - K * ce * np.cos(np.radians(az - ps)); off = math.atan2(np.mean(np.sin(r)), np.mean(np.cos(r)))
            v = np.mean(wr(r - off) ** 2)
            if best is None or v < best[0]: best = (v, ps, off)
        return best
    _, ps0, off0 = gf(azT, elT, dp)

    print(f"{args.rec}: {len(dp)} msgs\n1) SYNTHETIC (true geometry + injected phase noise):")
    for sig in (2, 10, 40, 90):
        es = []
        for _ in range(4):
            ds = wr(K * np.cos(np.radians(elT)) * np.cos(np.radians(azT - ps0)) + off0 + rng.normal(0, math.radians(sig), len(azT)))
            r = localize(la, lo, al, ds, lambda a, b: score(*azel(a, b, la, lo, al), ds)); es.append(err_m(*r)[0])
        print(f"   noise {sig:3d}° -> {np.median(es):8.0f} m")

    print("\n2) REAL (blind; truth EVAL-only):")
    r = localize(la, lo, al, dp, lambda a, b: score(*azel(a, b, la, lo, al), dp))
    e, E, N = err_m(*r); print(f"   {args.rec}: {e:.0f} m (E {E:+.0f}, N {N:+.0f})")

    print("\n3) SEMIPARAMETRIC directional nuisance g(az,el):")
    r_ns = localize(la, lo, al, dp, lambda a, b: score(*azel(a, b, la, lo, al), dp))
    acs = np.array(sorted(set(ic))); rng.shuffle(acs); A = set(acs[:len(acs) // 2])
    mA = np.array([x in A for x in ic]); mB = ~mA
    def sc_ho(a, b):
        az, el = azel(a, b, la, lo, al); return score(az, el, dp, gfit=mA, geval=mB)
    r_ho = localize(la, lo, al, dp, sc_ho)
    print(f"   no nuisance (all data):          {err_m(*r_ns)[0]:.0f} m")
    print(f"   held-out g (train A → test B):   {err_m(*r_ho)[0]:.0f} m  (genuine if ≪ no-nuisance)")

    print("\n4) CONVERGENCE across non-truth inits:")
    es = [err_m(*localize(la, lo, al, dp, lambda a, b: score(*azel(a, b, la, lo, al), dp), init=i))[0]
          for i in [(41.86, -87.62), (41.95, -87.70), (41.80, -87.55), (41.90, -87.55), (41.83, -87.72)]]
    print(f"   errors {[round(x) for x in es]} m (spread {np.std(es):.0f} m)")


if __name__ == "__main__":
    main()
