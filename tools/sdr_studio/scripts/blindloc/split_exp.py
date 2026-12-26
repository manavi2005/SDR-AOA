"""Train/test (by aircraft) split localization.

Protocol (isolates the nuisance's contribution):
  - fit psi* on TRAIN aircraft (argmax resultant over psi grid)
  - optionally learn semiparametric nuisance table on TRAIN residuals at psi*
  - score candidate R by the coherence-weighted resultant on the HELD-OUT TEST
    aircraft at psi* (offset absorbed), with nuisance subtracted if used
  - localizer picks R maximizing that held-out score; error = dist(R, truth)

The ONLY difference between the no-nuisance and semiparametric runs is the
nuisance table, so a change in held-out error is attributable to it.
"""
import math, numpy as np
import vlib as V
import localize as L


def score_split(d, rlat, rlon, train, test, use_nuisance):
    az, el = V.az_el_from(rlat, rlon, V.TRUTH_ALT, d['lat'], d['lon'], d['alt'])
    azt, elt = az[train], el[train]
    psi_grid = np.radians(np.arange(0, 360, 1.0))
    gt = V.build_g(azt, elt, psi_grid)
    _, kt, _ = V.resultant_over_psi(d['dphi'][train], d['coh'][train], gt)
    psi = psi_grid[kt]
    azs, els = az[test], el[test]
    g_test = V.K * np.cos(els) * np.cos(azs - psi)
    if use_nuisance:
        g_train = V.K * np.cos(elt) * np.cos(azt - psi)
        resid = np.angle(np.exp(1j * (d['dphi'][train] - g_train)))
        table = V.learn_nuisance(azt, elt, resid, d['coh'][train])
        g_test = g_test + V.apply_nuisance(azs, els, table)
    w = d['coh'][test]
    z = (w * np.exp(1j * (d['dphi'][test] - g_test))).sum()
    return np.abs(z) / w.sum()


def localize_split(d, train, test, center, use_nuisance,
                   schedule=((10, 1.0, 5.0), (2.0, 0.25, 2.0), (0.5, 0.1, 1.0))):
    clat, clon = center
    best = (clat, clon, -1)
    for (half, step, pstep) in schedule:
        lats, lons = L.grid_points(clat, clon, half, step)
        bscore = -1; bll = (clat, clon)
        for rlat in lats:
            for rlon in lons:
                s = score_split(d, rlat, rlon, train, test, use_nuisance)
                if s > bscore:
                    bscore = s; bll = (rlat, rlon)
        clat, clon = bll
        best = (bll[0], bll[1], bscore)
    err = V.haversine_m(best[0], best[1], V.TRUTH_LAT, V.TRUTH_LON) / 1000.0
    return best[0], best[1], best[2], err


def make_splits(d, nsplits, seed=0):
    ics = sorted(set(d['ic'].tolist()))
    rng = np.random.default_rng(seed)
    out = []
    for s in range(nsplits):
        perm = rng.permutation(ics)
        half = len(perm) // 2
        A = set(perm[:half].tolist()); B = set(perm[half:].tolist())
        trainA = np.array([i for i in range(d['n']) if d['ic'][i] in A])
        testA = np.array([i for i in range(d['n']) if d['ic'][i] in B])
        out.append((trainA, testA))
    return out
