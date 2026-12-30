"""Array geometry & steering vectors (pure NumPy, no I/O).

All angles follow the scene convention: azimuth clockwise from North, elevation
above the horizon, and the array->source unit vector

    u(az, el) = (sin az cos el,  cos az cos el,  sin el)        [East, North, Up]

The **far-field** steering vector for an antenna at position ``p`` (m) is
``a_i = exp(+j k p_i . u)`` with ``k = 2*pi/lambda``. The inter-antenna phase of a
plane wave is therefore ``dphi_ij = k (p_i - p_j) . u`` — the relation the ADS-B
geometry fit uses. The **finite-range** (spherical-wave) model uses true path
lengths ``r_i = |s - p_i|`` and ``a_i = exp(-j k (r_i - r_ref))``; it reduces to the
far-field form as range -> infinity (validated in the tests).
"""
from __future__ import annotations

import numpy as np

from .scene import Scene


def wavelength(scene: Scene) -> float:
    return scene.wavelength_m


def unit_vector(az_deg, el_deg) -> np.ndarray:
    """array->source unit vector(s). Scalars or broadcastable arrays accepted;
    a scalar elevation broadcasts against an array of azimuths and vice-versa."""
    az, el = np.broadcast_arrays(np.radians(az_deg), np.radians(el_deg))
    return np.stack(
        [np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)],
        axis=-1,
    )


def positions(scene: Scene, include_disabled: bool = False) -> np.ndarray:
    """(N,3) phase-centre positions (m) of (enabled) antennas."""
    ants = scene.antennas if include_disabled else scene.enabled_antennas()
    if not ants:
        return np.zeros((0, 3))
    return np.array([a.phase_centre() for a in ants], dtype=float)


def steering_far_field(pos: np.ndarray, az_deg, el_deg, lam: float) -> np.ndarray:
    """Far-field steering vector(s). ``pos`` is (N,3). Returns (N,) for scalar
    angles or (..., N) for arrays of angles."""
    u = unit_vector(az_deg, el_deg)                 # (...,3)
    k = 2.0 * np.pi / lam
    proj = np.tensordot(u, pos.T, axes=([-1], [0]))  # (..., N)
    return np.exp(1j * k * proj)


def steering_near_field(pos: np.ndarray, source_enu, lam: float,
                        ref: int = 0) -> np.ndarray:
    """Finite-range (spherical-wave) steering vector. ``source_enu`` is (3,) or
    (...,3). Referenced to antenna ``ref`` so a constant range term drops out."""
    s = np.asarray(source_enu, dtype=float)
    k = 2.0 * np.pi / lam
    diff = s[..., None, :] - pos[None, :, :] if s.ndim > 1 else s[None, :] - pos
    r = np.linalg.norm(diff, axis=-1)               # (...,N) or (N,)
    r_ref = r[..., ref:ref + 1]
    return np.exp(-1j * k * (r - r_ref))


def baselines(pos: np.ndarray):
    """All unique pairwise baseline vectors and lengths.

    Returns ``(pairs, vecs, lengths)`` where ``pairs`` is a list of (i,j) index
    tuples (i<j), ``vecs`` is (M,3) = p_j - p_i, ``lengths`` is (M,)."""
    n = len(pos)
    pairs, vecs = [], []
    for i in range(n):
        for j in range(i + 1, n):
            pairs.append((i, j))
            vecs.append(pos[j] - pos[i])
    vecs = np.array(vecs) if vecs else np.zeros((0, 3))
    lengths = np.linalg.norm(vecs, axis=-1) if len(vecs) else np.zeros((0,))
    return pairs, vecs, lengths


def measurement_rank(pos: np.ndarray, tol: float = 1e-6) -> int:
    """Rank of the baseline set = number of independent spatial dimensions the
    array can resolve (1 for a line, 2 for a planar array, 3 if non-coplanar)."""
    _, vecs, _ = baselines(pos)
    if len(vecs) == 0:
        return 0
    s = np.linalg.svd(vecs, compute_uv=False)
    smax = s[0] if len(s) else 0.0
    return int(np.sum(s > tol * max(smax, 1e-12)))


def physical_aperture(pos: np.ndarray) -> float:
    """Max element separation (m)."""
    _, _, L = baselines(pos)
    return float(L.max()) if len(L) else 0.0


def grating_lobes(baseline_len_m: float, lam: float):
    """Grating-lobe structure for a single baseline, evaluated in sine space near
    broadside. A baseline of ``d`` wavelengths produces ambiguous directions spaced
    ``Δsin θ = λ/d``; near broadside the angular spacing is ``≈ λ/d`` rad.

    Returns a dict with ``d_over_lambda``, ``n_grating`` (number of grating lobes in
    the visible hemisphere) and ``spacing_deg_broadside``.
    """
    if baseline_len_m <= 0:
        return {"d_over_lambda": 0.0, "n_grating": 0, "spacing_deg_broadside": 180.0}
    d_lam = baseline_len_m / lam
    # ambiguous orders m with |m/d_lam| <= 1 (visible, |sin|<=1), excluding m=0
    n = int(np.floor(d_lam))  # one on each side per order within the hemisphere
    spacing = np.degrees(np.arcsin(min(1.0, 1.0 / d_lam))) if d_lam >= 1 else 180.0
    return {
        "d_over_lambda": float(d_lam),
        "n_grating": int(2 * n),
        "spacing_deg_broadside": float(spacing),
    }


def summarize(scene: Scene) -> dict:
    """Live geometry readout for the array-designer panel."""
    pos = positions(scene)
    lam = wavelength(scene)
    pairs, vecs, L = baselines(pos)
    groups: dict[str, int] = {}
    for a in scene.enabled_antennas():
        groups[a.group] = groups.get(a.group, 0) + 1
    coherent_groups = sum(1 for g in scene.groups if g.coherent)
    # spatial DOF a beamformer can use is (elements in the largest coherent group) - 1
    best_grat = grating_lobes(float(L.max()) if len(L) else 0.0, lam)
    return {
        "n_antennas": len(pos),
        "wavelength_m": lam,
        "physical_aperture_m": physical_aperture(pos),
        "electrical_aperture_lambda": physical_aperture(pos) / lam if lam else 0.0,
        "measurement_rank": measurement_rank(pos),
        "n_baselines": len(pairs),
        "baseline_lengths_m": [round(float(x), 4) for x in L],
        "baseline_lengths_lambda": [round(float(x) / lam, 3) for x in L],
        "baseline_vectors_m": [[round(float(c), 4) for c in v] for v in vecs],
        "coherent_groups": coherent_groups,
        "group_sizes": groups,
        "spatial_dof": max(0, (max(groups.values()) if groups else 0) - 1),
        "longest_baseline": best_grat,
        "pairs": pairs,
    }
