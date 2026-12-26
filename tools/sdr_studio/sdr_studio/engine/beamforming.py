"""Beamforming laboratory engine (pure NumPy).

Weights are computed against the shared array geometry (far-field steering) or
against the multipath-distorted channel (empirical steering). Supported methods:
delay-and-sum (DAS), equal-gain combining (EGC), maximal-ratio combining (MRC),
zero-forcing (ZF), MVDR/Capon, MPDR and LCMV.

Note on ZF vs MVDR: they are *not* universally identical. MVDR -> ZF only as the
interference-to-noise ratio grows (R becomes dominated by the interference
subspace) and with no steering mismatch; at finite INR MVDR trades a little
interferer leakage for white-noise-gain, and the two diverge. The lab computes
both so the convergence can be seen rather than asserted.
"""
from __future__ import annotations

import numpy as np

from .scene import Scene
from . import geometry as geom
from . import propagation as prop


def steer(scene: Scene, az_deg, el_deg) -> np.ndarray:
    return geom.steering_far_field(geom.positions(scene), az_deg, el_deg, scene.wavelength_m)


def _dir_of_source(scene: Scene, src) -> tuple[float, float]:
    """Azimuth/elevation (deg) of a source as seen from the array origin."""
    s = np.array(src.position_enu(0.0))
    r = np.linalg.norm(s)
    el = np.degrees(np.arcsin(np.clip(s[2] / max(r, 1e-9), -1, 1)))
    az = np.degrees(np.arctan2(s[0], s[1])) % 360.0   # from North, clockwise
    return az, el


def covariance(scene: Scene, desired_idx: int, interferer_idx: list[int],
               include_desired: bool = False, diagonal_load_db: float = -30.0):
    """Spatial covariance ``R``. Interferers (and, for MPDR, the desired signal)
    enter as rank-1 outer products scaled by power; white noise sets the floor from
    ``scene.noise.snr_db``. ``diagonal_load_db`` stabilises the inverse."""
    N = len(geom.positions(scene))
    snr = scene.noise.snr_db if scene.noise.enabled else 60.0
    noise_p = 10 ** (-snr / 10.0)
    R = noise_p * np.eye(N, dtype=complex)
    idxs = list(interferer_idx) + ([desired_idx] if include_desired else [])
    for k in idxs:
        src = scene.sources[k]
        az, el = _dir_of_source(scene, src)
        a = steer(scene, az, el)
        p = 10 ** ((src.power_dbm - (-60.0)) / 10.0)   # relative to a -60 dBm ref
        R += p * np.outer(a, np.conj(a))
    R += (10 ** (diagonal_load_db / 10.0)) * np.trace(R).real / N * np.eye(N)
    return R


def weights(scene: Scene, method: str, desired_idx: int = 0,
            interferer_idx: list[int] | None = None, empirical: bool = False,
            level: int = 1) -> np.ndarray:
    interferer_idx = interferer_idx or []
    src = scene.sources[desired_idx]
    az, el = _dir_of_source(scene, src)
    if empirical:
        a_d = prop.channel_vector(scene, src.position_enu(0.0), level=level)
    else:
        a_d = steer(scene, az, el)
    N = len(a_d)
    method = method.lower()
    if method == "das":
        w = a_d / N
    elif method == "egc":
        w = np.exp(1j * np.angle(a_d)) / N
    elif method == "mrc":
        w = a_d / (np.vdot(a_d, a_d).real + 1e-18)
    elif method in ("zf", "lcmv"):
        cols = [a_d] + [steer(scene, *_dir_of_source(scene, scene.sources[k]))
                        for k in interferer_idx]
        Cc = np.column_stack(cols)                 # (N, K)
        f = np.zeros(Cc.shape[1], dtype=complex); f[0] = 1.0
        # min-norm solution to C^H w = f
        w = Cc @ np.linalg.pinv(Cc.conj().T @ Cc) @ f
    elif method in ("mvdr", "capon", "mpdr"):
        R = covariance(scene, desired_idx, interferer_idx,
                       include_desired=(method == "mpdr"))
        Rinv = np.linalg.pinv(R)
        w = Rinv @ a_d / (np.conj(a_d) @ Rinv @ a_d + 1e-18)
    else:
        raise ValueError(f"unknown beamformer '{method}'")
    return w


def pattern(scene: Scene, w: np.ndarray, el_deg: float = 5.0, n_az: int = 721):
    """Power beam pattern (dB, normalised to its own peak) over an azimuth cut."""
    pos = geom.positions(scene)
    az = np.linspace(0, 360, n_az)
    A = geom.steering_far_field(pos, az, el_deg, scene.wavelength_m)   # (n_az, N)
    resp = A @ np.conj(w)
    p = np.abs(resp) ** 2
    p_db = 10 * np.log10(p / (p.max() + 1e-18) + 1e-18)
    return az.tolist(), [float(x) for x in p_db]


def pattern_2d(scene: Scene, w: np.ndarray, n_az: int = 121, n_el: int = 46,
               el_max: float = 90.0):
    """Power beam pattern (dB, peak-normalised) over an azimuth x elevation grid.

    Returns ``(az, el, p_db)`` where ``p_db`` is ``n_el`` rows of ``n_az`` values.
    Used to draw the 3-D directivity balloon.
    """
    pos = geom.positions(scene)
    az = np.linspace(0, 360, n_az)
    el = np.linspace(0, el_max, n_el)
    lam = scene.wavelength_m
    P = np.empty((n_el, n_az))
    for i, e in enumerate(el):
        A = geom.steering_far_field(pos, az, float(e), lam)   # (n_az, N)
        resp = A @ np.conj(w)
        P[i] = np.abs(resp) ** 2
    p_db = 10 * np.log10(P / (P.max() + 1e-18) + 1e-18)
    return az.tolist(), el.tolist(), [[float(v) for v in row] for row in p_db]


def metrics(scene: Scene, w: np.ndarray, desired_idx: int,
            interferer_idx: list[int]) -> dict:
    a_d = steer(scene, *_dir_of_source(scene, scene.sources[desired_idx]))
    g_d = np.abs(np.vdot(w, a_d)) ** 2
    wng = g_d / (np.vdot(w, w).real + 1e-18)       # white-noise gain
    nulls = {}
    for k in interferer_idx:
        a_i = steer(scene, *_dir_of_source(scene, scene.sources[k]))
        g_i = np.abs(np.vdot(w, a_i)) ** 2
        nulls[scene.sources[k].id] = float(10 * np.log10((g_i + 1e-18) / (g_d + 1e-18)))
    # output SINR with the interference+noise covariance
    R_in = covariance(scene, desired_idx, interferer_idx, include_desired=False)
    sig = 10 ** ((scene.sources[desired_idx].power_dbm - (-60.0)) / 10.0)
    sinr = sig * g_d / (np.conj(w) @ R_in @ w).real
    return {
        "white_noise_gain_db": float(10 * np.log10(wng + 1e-18)),
        "array_gain_db": float(10 * np.log10(len(a_d))),
        "null_depth_db": nulls,
        "output_sinr_db": float(10 * np.log10(max(sinr, 1e-18))),
    }
