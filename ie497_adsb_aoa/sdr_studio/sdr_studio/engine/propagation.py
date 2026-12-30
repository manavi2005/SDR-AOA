"""Propagation & multipath (pure NumPy).

Modelling levels (clearly bounded — the engine never pretends to be a full-wave
solver):

* **Level 1** — direct path only (free-space geometric), plus whatever
  direction-(in)dependent phase errors a lab injects via :mod:`calibration`.
* **Level 2** — direct + a single specular reflector (image-source method with a
  finite-surface visibility test and a Rayleigh roughness factor).
* **Level 3** — direct + several physically-constrained specular reflectors
  (first-order; no inter-reflector bounces).
* **Level 4** — Level 3 + a statistical diffuse cluster (seeded random scatterers
  drawn around a surface) for a Rician-style envelope.

Each propagation path is reduced to a geometric amplitude ``a`` (real >= 0) and a
delay ``tau = r/c``. The complex channel at frequency ``f`` is
``H(f) = sum_p a_p * exp(-j 2*pi*f*tau_p)``; at the carrier this gives the
per-antenna complex gain whose pairwise argument is the inter-channel phase.
The direct path uses a ``1/r`` amplitude; specular paths additionally carry the
complex reflection coefficient and roughness factor. Absolute scale is arbitrary
(every lab works with ratios / phases), so ``1/r`` is referenced to 1 m.
"""
from __future__ import annotations

import numpy as np

from .scene import Scene, Reflector, C_LIGHT
from . import geometry as geom


# --------------------------------------------------------------------------- #
# Reflector helpers
# --------------------------------------------------------------------------- #
def _plane(refl: Reflector):
    """Return (center, unit-normal) for a reflector, honouring ``ground``/``rooftop``
    height shortcuts."""
    c = np.array(refl.center, dtype=float)
    if refl.kind in ("ground", "rooftop"):
        c = np.array([c[0], c[1], refl.z0], dtype=float)
        n = np.array([0.0, 0.0, 1.0])
    else:
        n = np.array(refl.normal, dtype=float)
    nn = np.linalg.norm(n)
    n = n / nn if nn > 0 else np.array([0.0, 0.0, 1.0])
    return c, n


def _inplane_axes(n: np.ndarray):
    ref = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u1 = np.cross(n, ref); u1 /= np.linalg.norm(u1)
    u2 = np.cross(n, u1);  u2 /= np.linalg.norm(u2)
    return u1, u2


def _image_point(s: np.ndarray, c: np.ndarray, n: np.ndarray) -> np.ndarray:
    return s - 2.0 * np.dot(s - c, n) * n


# Material complex permittivity: (relative eps_r, conductivity sigma S/m).
# Imag part at the carrier = 60*lambda*sigma = sigma/(omega*eps0).
_MATERIALS = {
    "water_fresh": (80.0, 0.05),    # Lake Michigan (freshwater, low conductivity)
    "water_sea":   (70.0, 5.0),     # sea water (high conductivity)
    "concrete":    (5.5, 0.015),    # dry/urban concrete
    "soil":        (15.0, 0.005),   # average ground
    "metal":       (1.0, 1.0e7),    # ~ perfect conductor
}


def _fresnel_gamma(material: str, grazing: float, pol: str, lam: float) -> complex:
    """Complex Fresnel reflection coefficient at a grazing angle (rad from the
    surface) for the given material and incident polarization (H | V). Physically
    grounded: at grazing incidence both polarizations -> -1; metal -> ~-1 at all
    angles; vertical pol shows the pseudo-Brewster dip over water/soil."""
    eps_r, sigma = _MATERIALS[material]
    eps = eps_r - 1j * 60.0 * lam * sigma
    th_i = np.pi / 2.0 - grazing                 # incidence angle from the normal
    cos_i = np.cos(th_i)
    root = np.sqrt(eps - np.sin(th_i) ** 2)
    if pol == "H":                               # E perpendicular to plane of incidence
        return (cos_i - root) / (cos_i + root)
    return (eps * cos_i - root) / (eps * cos_i + root)   # vertical


def _specular_path(p: np.ndarray, s: np.ndarray, refl: Reflector, lam: float):
    """Return (amp, tau, meta) for the specular path p<-reflector<-s, or None if the
    reflection is not geometrically valid (wrong side, off the finite surface,
    blocked). ``amp`` is the real geometric amplitude; the complex reflection
    coefficient is folded in by the caller as a phasor."""
    c, n = _plane(refl)
    ds = np.dot(s - c, n)
    dp = np.dot(p - c, n)
    if ds == 0 or dp == 0 or np.sign(ds) != np.sign(dp):
        return None  # source & receiver must be on the same side of the surface
    s_img = _image_point(s, c, n)
    seg = p - s_img
    denom = np.dot(seg, n)
    if abs(denom) < 1e-12:
        return None
    t = np.dot(c - s_img, n) / denom
    if t <= 0 or t >= 1:
        return None
    x = s_img + t * seg                       # reflection point on the plane
    # finite-surface bounds (ground is treated as infinite)
    if refl.kind != "ground":
        u1, u2 = _inplane_axes(n)
        if abs(np.dot(x - c, u1)) > refl.size[0] / 2 or \
           abs(np.dot(x - c, u2)) > refl.size[1] / 2:
            return None
    r1 = np.linalg.norm(x - s)
    r2 = np.linalg.norm(p - x)
    r = r1 + r2
    # Rayleigh roughness factor from the grazing angle at the reflection point
    inc = (x - s) / max(r1, 1e-9)
    grazing = np.arcsin(min(1.0, abs(np.dot(inc, n))))   # angle from the surface
    k = 2 * np.pi / lam
    rough = np.exp(-2.0 * (k * refl.roughness_m * np.sin(grazing)) ** 2)
    # Reflection coefficient: physically-grounded Fresnel when a material is set,
    # else the reflector's own fixed (gamma_amp, gamma_phase_deg).
    mat = getattr(refl, "material", "custom")
    if mat in _MATERIALS:
        g = _fresnel_gamma(mat, grazing, getattr(refl, "pol", "V"), lam)
        gamma_amp, gamma_phase = abs(g), float(np.degrees(np.angle(g)))
    else:
        gamma_amp, gamma_phase = refl.gamma_amp, refl.gamma_phase_deg
    amp = gamma_amp * rough / max(r, 1.0)
    tau = r / C_LIGHT
    meta = {"kind": refl.kind, "id": refl.id, "length_m": float(r),
            "reflection_point": [float(v) for v in x], "grazing_deg": float(np.degrees(grazing)),
            "gamma_amp": float(gamma_amp), "gamma_phase_deg": gamma_phase}
    return amp, tau, meta


def _point_scatter_path(p, s, refl: Reflector, lam):
    x = np.array(refl.center, dtype=float)
    r = np.linalg.norm(x - s) + np.linalg.norm(p - x)
    amp = refl.gamma_amp / max(r, 1.0)
    meta = {"kind": "point", "id": refl.id, "length_m": float(r),
            "reflection_point": [float(v) for v in x],
            "gamma_phase_deg": refl.gamma_phase_deg}
    return amp, r / C_LIGHT, meta


def _antenna_gain(ant_pattern: str, n_exp: float, u: np.ndarray) -> float:
    """Real voltage gain of a simple pattern toward unit vector ``u`` (array->source)."""
    if ant_pattern == "isotropic":
        return 1.0
    if ant_pattern == "dipole_v":                 # vertical dipole: ~cos(el)
        el = np.arcsin(np.clip(u[2], -1, 1))
        return float(abs(np.cos(el)))
    if ant_pattern == "patch_up":                 # upward patch: cos^n(zenith)
        zen = np.arccos(np.clip(u[2], -1, 1))
        return float(max(0.0, np.cos(zen)) ** n_exp)
    return 1.0


# --------------------------------------------------------------------------- #
# Path enumeration & channel
# --------------------------------------------------------------------------- #
def paths_to_antenna(scene: Scene, p: np.ndarray, s: np.ndarray, level: int = 3):
    """List of path dicts {amp, phase0, tau, length_m, kind, ...} from source ``s``
    (ENU m) to antenna ``p`` (ENU m). ``phase0`` is an extra constant phase (rad)
    carried by the reflection coefficient; the propagation phase ``-2πf τ`` is added
    per frequency by the channel routine."""
    lam = scene.wavelength_m
    r0 = float(np.linalg.norm(s - p))
    out = [{"amp": 1.0 / max(r0, 1.0), "phase0": 0.0, "tau": r0 / C_LIGHT,
            "length_m": r0, "kind": "direct", "id": "los",
            "reflection_point": None}]
    if level >= 2:
        for refl in scene.reflectors:
            if not refl.enabled:
                continue
            if refl.kind == "point":
                res = _point_scatter_path(p, s, refl, lam)
            else:
                res = _specular_path(p, s, refl, lam)
            if res is None:
                continue
            amp, tau, meta = res
            out.append({"amp": float(amp),
                        "phase0": np.radians(meta.pop("gamma_phase_deg")),
                        "tau": float(tau), **meta})
            if level < 3:
                break  # Level 2 = single reflector
    return out


def channel_vector(scene: Scene, source_enu, level: int = 3,
                   freq: float | None = None, apply_pattern: bool = True) -> np.ndarray:
    """Per-antenna complex channel ``H_i`` at ``freq`` (default carrier)."""
    f = scene.carrier_hz if freq is None else freq
    pos = geom.positions(scene)
    s = np.asarray(source_enu, dtype=float)
    H = np.zeros(len(pos), dtype=complex)
    ants = scene.enabled_antennas()
    for i, p in enumerate(pos):
        u = (s - p); u = u / max(np.linalg.norm(u), 1e-9)
        g = _antenna_gain(ants[i].pattern, ants[i].pattern_n, u) if apply_pattern else 1.0
        acc = 0j
        for pa in paths_to_antenna(scene, p, s, level):
            acc += pa["amp"] * np.exp(1j * pa["phase0"]) * np.exp(-1j * 2 * np.pi * f * pa["tau"])
        H[i] = g * acc
    return H


def inter_channel(scene: Scene, source_enu, ref: int = 0, level: int = 3) -> dict:
    """Per-antenna inter-channel phase (deg, referenced to antenna ``ref``) and
    amplitude ratio for a source, under the chosen modelling level."""
    H = channel_vector(scene, source_enu, level=level)
    if len(H) == 0:
        return {"dphi_deg": [], "amp_ratio_db": [], "H_real": [], "H_imag": []}
    rel = H * np.conj(H[ref]) / (abs(H[ref]) ** 2 + 1e-18)
    dphi = np.degrees(np.angle(rel))
    amp_db = 20 * np.log10(np.abs(H) / (np.abs(H[ref]) + 1e-18) + 1e-18)
    return {
        "dphi_deg": [float(x) for x in dphi],
        "amp_ratio_db": [float(x) for x in amp_db],
        "H_real": [float(x.real) for x in H],
        "H_imag": [float(x.imag) for x in H],
    }


def frequency_response(scene: Scene, antenna_index: int, source_enu,
                       freqs: np.ndarray, level: int = 3) -> np.ndarray:
    """Complex channel ``H(f)`` at one antenna across a band (relative to carrier
    frequencies)."""
    pos = geom.positions(scene)
    p = pos[antenna_index]
    s = np.asarray(source_enu, dtype=float)
    paths = paths_to_antenna(scene, p, s, level)
    f = np.asarray(freqs, dtype=float)[:, None]
    amp = np.array([pa["amp"] for pa in paths])[None, :]
    ph0 = np.array([pa["phase0"] for pa in paths])[None, :]
    tau = np.array([pa["tau"] for pa in paths])[None, :]
    return (amp * np.exp(1j * ph0) * np.exp(-1j * 2 * np.pi * f * tau)).sum(axis=1)


def impulse_taps(scene: Scene, antenna_index: int, source_enu, level: int = 3):
    """Path taps {delay_ns (excess over direct), amp, kind} for the impulse response."""
    pos = geom.positions(scene)
    paths = paths_to_antenna(scene, pos[antenna_index], np.asarray(source_enu, float), level)
    t0 = min(pa["tau"] for pa in paths)
    return [{"excess_ns": (pa["tau"] - t0) * 1e9, "amp": pa["amp"],
             "kind": pa["kind"], "length_m": pa["length_m"]} for pa in paths]
