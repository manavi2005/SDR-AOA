"""Receiver self-localization laboratory engine (pure NumPy + SciPy).

The receiver's unknown 2-D position ``r0`` (E, N; Up assumed known) is estimated
from the inter-antenna carrier phase of many aircraft at *known* absolute
positions. For each aircraft ``j`` and baseline ``b_m`` the model phase is

    phi_jm(r0) = k * b_m . u_j(r0) + c_m ,   u_j = (A_j - r0)/|A_j - r0|

(finite-range: the direction depends on where the receiver is). Estimation
minimises the coherence-weighted **wrapped** residual over ``r0`` and the per-
baseline constant ``c_m``. The lab exposes Fisher information / CRLB, the full
objective landscape (ambiguity peaks included) and — crucially — lets you inject a
structured directional phase error and watch a *formally precise* estimate become
*systematically wrong* (the receiver bias the ADS-B campaign kept hitting).

Honesty: blind estimators are initialised from a grid search over the prior box,
never from the true receiver coordinate.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize

from .scene import Scene
from . import geometry as geom


def draw_traffic(n: int, az_lo=200.0, az_hi=320.0, el_lo=1.0, el_hi=15.0,
                 range_km_lo=8.0, range_km_hi=45.0, seed: int = 0) -> np.ndarray:
    """Absolute aircraft ENU positions (m), drawn from an azimuth/elevation/range
    box. The default box mimics the observed W->NW traffic of the ADS-B captures."""
    rng = np.random.default_rng(seed)
    az = np.radians(rng.uniform(az_lo, az_hi, n))
    el = np.radians(rng.uniform(el_lo, el_hi, n))
    r = rng.uniform(range_km_lo, range_km_hi, n) * 1e3
    return np.stack([r * np.sin(az) * np.cos(el),
                     r * np.cos(az) * np.cos(el),
                     r * np.sin(el)], axis=1)


def _dirs(aircraft: np.ndarray, r0) -> np.ndarray:
    d = aircraft - np.asarray(r0, float)
    return d / np.linalg.norm(d, axis=1, keepdims=True)


def _model_phase(aircraft, r0, bvecs, lam):
    """(n_aircraft, n_baselines) model phase (rad), constants excluded."""
    u = _dirs(aircraft, r0)
    k = 2 * np.pi / lam
    return k * (u @ bvecs.T)


def _wrap(x):
    return (x + np.pi) % (2 * np.pi) - np.pi


def structured_phase(aircraft, r0, amp_deg, az0_deg):
    """An ell=1 directional phase error A*cos(az-az0) (rad), the kind that biases
    the receiver fix while leaving the formal variance small."""
    u = _dirs(aircraft, r0)
    az = np.arctan2(u[:, 0], u[:, 1])
    return np.radians(amp_deg) * np.cos(az - np.radians(az0_deg))


def simulate(scene: Scene, aircraft: np.ndarray, true_receiver,
             phase_noise_deg=8.0, struct_amp_deg=0.0, struct_az_deg=0.0,
             seed: int = 0):
    """Synthesise wrapped measured phases at ``true_receiver`` for every aircraft x
    baseline, with per-aircraft noise and an optional structured directional bias."""
    rng = np.random.default_rng(seed)
    pos = geom.positions(scene)
    _, bvecs, _ = geom.baselines(pos)
    lam = scene.wavelength_m
    phi = _model_phase(aircraft, true_receiver, bvecs, lam)
    phi = phi + structured_phase(aircraft, true_receiver, struct_amp_deg, struct_az_deg)[:, None]
    phi = phi + np.radians(phase_noise_deg) * rng.standard_normal(phi.shape)
    return {"meas": _wrap(phi), "bvecs": bvecs, "aircraft": aircraft, "lam": lam}


def _cost(r0, meas, aircraft, bvecs, lam):
    """Wrapped least-squares cost, profiled over the per-baseline constant c_m."""
    model = _model_phase(aircraft, r0, bvecs, lam)
    resid = _wrap(meas - model)
    # profile out c_m via the circular mean of the residual per baseline
    c = np.angle(np.exp(1j * resid).mean(axis=0, keepdims=True))
    return float(np.sum(_wrap(resid - c) ** 2))


def objective_landscape(sim, half_m=400.0, n=61, center=(0.0, 0.0)):
    """Cost over an (E,N) grid about ``center`` — reveals the basin and any
    competing ambiguity peaks."""
    es = np.linspace(center[0] - half_m, center[0] + half_m, n)
    ns = np.linspace(center[1] - half_m, center[1] + half_m, n)
    Z = np.empty((n, n))
    for ie, e in enumerate(es):
        for jn, nn in enumerate(ns):
            Z[jn, ie] = _cost([e, nn, 0.0], sim["meas"], sim["aircraft"],
                              sim["bvecs"], sim["lam"])
    return {"E": es.tolist(), "N": ns.tolist(), "cost": Z.tolist()}


def localize(sim, prior_half_m=400.0, n_grid=31, n_starts=6, seed: int = 0):
    """Blind estimate of the receiver (E,N): coarse grid over the prior box, then
    local refinement from the best starts. Never uses the true position."""
    rng = np.random.default_rng(seed)
    aircraft, bvecs, lam = sim["aircraft"], sim["bvecs"], sim["lam"]
    meas = sim["meas"]
    es = np.linspace(-prior_half_m, prior_half_m, n_grid)
    grid = [(e, nn) for e in es for nn in es]
    grid.sort(key=lambda p: _cost([p[0], p[1], 0.0], meas, aircraft, bvecs, lam))
    best = None
    for st in grid[:n_starts]:
        r = minimize(lambda x: _cost([x[0], x[1], 0.0], meas, aircraft, bvecs, lam),
                     np.array(st), method="Nelder-Mead",
                     options={"xatol": 1e-3, "fatol": 1e-6, "maxiter": 2000})
        if best is None or r.fun < best.fun:
            best = r
    return {"est_E": float(best.x[0]), "est_N": float(best.x[1]), "cost": float(best.fun)}


def fisher(sim, r0, sigma_deg=8.0):
    """2x2 Fisher information for (E,N) at ``r0`` and the CRLB error ellipse.

    ``dphi/dr0 = -(k/rho)(I - u u^T) b`` projected onto E,N. Returns the information
    matrix, CRLB (sigma_E, sigma_N), and the 1-sigma ellipse (semi-axes + angle)."""
    aircraft, bvecs, lam = sim["aircraft"], sim["bvecs"], sim["lam"]
    k = 2 * np.pi / lam
    sigma = np.radians(sigma_deg)
    d = aircraft - np.asarray(r0, float)
    rho = np.linalg.norm(d, axis=1)
    u = d / rho[:, None]
    J = np.zeros((2, 2))
    for j in range(len(aircraft)):
        P = np.eye(3) - np.outer(u[j], u[j])
        for m in range(len(bvecs)):
            g = -(k / rho[j]) * (P @ bvecs[m])   # (3,) phase gradient wrt r0
            g2 = g[:2]                            # E,N
            J += np.outer(g2, g2) / sigma ** 2
    crlb = np.linalg.pinv(J)
    w, V = np.linalg.eigh(crlb)
    w = np.clip(w, 0, None)
    order = np.argsort(w)[::-1]
    ang = float(np.degrees(np.arctan2(V[1, order[0]], V[0, order[0]])))
    return {
        "info_matrix": J.tolist(),
        "crlb_sigma_E_m": float(np.sqrt(crlb[0, 0])),
        "crlb_sigma_N_m": float(np.sqrt(crlb[1, 1])),
        "ellipse_semi_m": [float(np.sqrt(w[order[0]])), float(np.sqrt(w[order[1]]))],
        "ellipse_angle_deg": ang,
        "info_rank": int(np.linalg.matrix_rank(J, tol=1e-9 * (np.trace(J) + 1e-18))),
    }


def gauge_demo(sim, r0, scales=None):
    """Illustrate the baseline-length <-> directional-phase gauge: scale every
    baseline by ``s`` and re-fit the per-aircraft constant; a near-flat cost vs
    ``s`` shows the directions that a receiver-fixed calibration cannot separate."""
    if scales is None:
        scales = np.linspace(0.9, 1.1, 41)
    aircraft, bvecs, lam = sim["aircraft"], sim["bvecs"], sim["lam"]
    out = []
    for s in scales:
        model = _model_phase(aircraft, r0, bvecs * s, lam)
        resid = _wrap(sim["meas"] - model)
        c = np.angle(np.exp(1j * resid).mean(axis=0, keepdims=True))
        out.append(float(np.sum(_wrap(resid - c) ** 2)))
    return {"scale": [float(x) for x in scales], "cost": out}
