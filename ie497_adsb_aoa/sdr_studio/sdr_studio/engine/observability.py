"""Observability & integrity analyzer engine (pure NumPy).

Builds the measurement Jacobian of the inter-antenna phases with respect to a joint
parameter vector and exposes its SVD so the UI can show *why* a configuration is (or
is not) identifiable:

    theta = [ r_E, r_N, baseline_scale, dir_phase_cos, dir_phase_sin ]

* ``r_E, r_N``      — receiver position (m)
* ``baseline_scale`` — an isotropic scaling of every baseline (the length gauge)
* ``dir_phase_cos/sin`` — an ell=1 directional phase ``c1 cos az + c2 sin az`` added
  to every measurement (the direction gauge the research found entangled with the
  baseline).

Small singular values are weak / gauge directions. The classic result the ADS-B
campaign hit — baseline length trades against directional phase — appears here as a
near-null singular direction mixing ``baseline_scale`` with ``dir_phase_*``, and it
does **not** go away by adding more aircraft (only by adding an independent
observable, e.g. a non-coplanar baseline or group delay).
"""
from __future__ import annotations

import numpy as np

from . import geometry as geom
from . import localization as loc

PARAM_NAMES = ["r_E", "r_N", "baseline_scale", "dir_phase_cos", "dir_phase_sin"]


def _model(theta, aircraft, bvecs, lam, r0_ref):
    rE, rN, s, c1, c2 = theta
    r0 = [r0_ref[0] + rE, r0_ref[1] + rN, 0.0]
    u = loc._dirs(aircraft, r0)
    k = 2 * np.pi / lam
    phi = k * (u @ (bvecs * s).T)                         # (nj, nm)
    az = np.arctan2(u[:, 0], u[:, 1])
    phi = phi + (c1 * np.cos(az) + c2 * np.sin(az))[:, None]
    return phi.reshape(-1)


def jacobian(sim, r0_ref=(0.0, 0.0), sigma_deg=8.0, eps=1e-4):
    aircraft, bvecs, lam = sim["aircraft"], sim["bvecs"], sim["lam"]
    theta0 = np.array([0.0, 0.0, 1.0, 0.0, 0.0])
    m0 = _model(theta0, aircraft, bvecs, lam, r0_ref)
    J = np.zeros((m0.size, theta0.size))
    steps = np.array([eps, eps, eps, eps, eps])
    for i in range(theta0.size):
        tp = theta0.copy(); tp[i] += steps[i]
        tm = theta0.copy(); tm[i] -= steps[i]
        J[:, i] = (_model(tp, aircraft, bvecs, lam, r0_ref) -
                   _model(tm, aircraft, bvecs, lam, r0_ref)) / (2 * steps[i])
    return J / np.radians(sigma_deg)                       # whiten by measurement noise


def analyze(sim, r0_ref=(0.0, 0.0), sigma_deg=8.0) -> dict:
    J = jacobian(sim, r0_ref, sigma_deg)
    U, S, Vt = np.linalg.svd(J, full_matrices=False)
    smax = S[0] if len(S) else 0.0
    tol = 1e-6 * max(smax, 1e-12)
    rank = int(np.sum(S > tol))
    cond = float(smax / S[-1]) if S[-1] > 0 else float("inf")
    # Near-degenerate directions: weakly observable (not exactly rank-deficient, but
    # dominated by noise). This — not exact rank loss — is what the ADS-B campaign hit.
    near_gauge = int(np.sum(S < 1e-3 * max(smax, 1e-12)))
    # weakest parameter-space direction (the dominant gauge/ambiguity)
    weak_vec = Vt[-1]
    weak = sorted(zip(PARAM_NAMES, np.abs(weak_vec)), key=lambda x: -x[1])
    # Fisher = J^T J; correlation from its pseudo-inverse (covariance)
    F = J.T @ J
    cov = np.linalg.pinv(F)
    d = np.sqrt(np.clip(np.diag(cov), 1e-30, None))
    corr = cov / np.outer(d, d)
    return {
        "param_names": PARAM_NAMES,
        "singular_values": [float(x) for x in S],
        "rank": rank,
        "n_params": int(J.shape[1]),
        "condition_number": cond,
        "fisher_matrix": F.tolist(),
        "correlation_matrix": corr.tolist(),
        "weakest_direction": {name: float(v) for name, v in zip(PARAM_NAMES, weak_vec)},
        "weakest_loading": weak,
        "gauge_freedoms": int(J.shape[1] - rank),
        "near_gauge_freedoms": near_gauge,
    }
