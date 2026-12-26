"""Localizer: grid search over candidate receiver positions.
Score(R) = max over psi of coherence-weighted wrapped resultant.
Optional semiparametric nuisance trained on a train aircraft subset, scored
on a test subset.
"""
import math, numpy as np
import vlib as V


def _meters_per_deg(lat):
    mlat = 111132.0
    mlon = 111320.0 * math.cos(math.radians(lat))
    return mlat, mlon


def grid_points(clat, clon, half_km, step_km):
    mlat, mlon = _meters_per_deg(clat)
    n = int(round(half_km / step_km))
    offs = np.arange(-n, n + 1) * step_km * 1000.0
    lats = clat + offs / mlat
    lons = clon + offs / mlon
    return lats, lons


def score_R(d, idxs_score, rlat, rlon, psi_grid, train_idxs=None):
    """Coherence of candidate R on the scoring set idxs_score.
    If train_idxs given -> semiparametric: psi and nuisance are learned on
    train_idxs, scored on idxs_score.  Else: psi optimised on idxs_score."""
    az, el = V.az_el_from(rlat, rlon, V.TRUTH_ALT, d['lat'], d['lon'], d['alt'])
    if train_idxs is None:
        azs, els = az[idxs_score], el[idxs_score]
        g = V.build_g(azs, els, psi_grid)
        r, k, off = V.resultant_over_psi(d['dphi'][idxs_score], d['coh'][idxs_score], g)
        return r
    # train: find best psi on train set
    azt, elt = az[train_idxs], el[train_idxs]
    gt = V.build_g(azt, elt, psi_grid)
    rt, kt, offt = V.resultant_over_psi(d['dphi'][train_idxs], d['coh'][train_idxs], gt)
    psi = psi_grid[kt]
    # residual on train at that psi, learn nuisance
    g_train = V.K * np.cos(elt) * np.cos(azt - psi)
    resid = np.angle(np.exp(1j * (d['dphi'][train_idxs] - g_train)))
    table = V.learn_nuisance(azt, elt, resid, d['coh'][train_idxs])
    # score on test at same psi, subtract parametric + nuisance; offset absorbed
    azs, els = az[idxs_score], el[idxs_score]
    g_test = V.K * np.cos(els) * np.cos(azs - psi) + V.apply_nuisance(azs, els, table)
    w = d['coh'][idxs_score]
    z = (w * np.exp(1j * (d['dphi'][idxs_score] - g_test))).sum()
    return np.abs(z) / w.sum()


def localize(d, idxs_score, center, train_idxs=None,
             schedule=((20, 2.0, 5.0), (3.0, 0.25, 1.0)), verbose=False):
    """Coarse-to-fine. schedule = list of (half_km, step_km, psi_step_deg).
    center = (lat,lon). Returns (best_lat,best_lon,best_score,err_km)."""
    clat, clon = center
    best = None
    for (half, step, pstep) in schedule:
        psi_grid = np.radians(np.arange(0, 360, pstep))
        lats, lons = grid_points(clat, clon, half, step)
        bscore = -1; bll = (clat, clon)
        for rlat in lats:
            for rlon in lons:
                s = score_R(d, idxs_score, rlat, rlon, psi_grid, train_idxs)
                if s > bscore:
                    bscore = s; bll = (rlat, rlon)
        clat, clon = bll
        best = (bll[0], bll[1], bscore)
        if verbose:
            err = V.haversine_m(bll[0], bll[1], V.TRUTH_LAT, V.TRUTH_LON) / 1000.0
            print(f"    stage half={half} step={step}: best=({bll[0]:.4f},{bll[1]:.4f}) "
                  f"score={bscore:.4f} err={err:.2f}km")
    err = V.haversine_m(best[0], best[1], V.TRUTH_LAT, V.TRUTH_LON) / 1000.0
    return best[0], best[1], best[2], err
