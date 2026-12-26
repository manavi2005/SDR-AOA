"""Shared scene & experiment schema.

A :class:`Scene` is the single source of truth that every laboratory consumes:
antenna coordinates, receiver (coherence) properties, RF sources and their
trajectories, the propagation environment, carrier/sample-rate/bandwidth, a
calibration/impairment model, a noise model and a random seed.

Conventions (fixed everywhere in the engine):

* Coordinates are **local ENU** in metres: ``+x = East, +y = North, +z = Up``,
  origin at the array/receiver reference point.
* **Azimuth** is measured **clockwise from North** (deg); **elevation** is above
  the horizon (deg). The unit vector pointing from the array *toward* a source is
  ``u = (sin(az)cos(el), cos(az)cos(el), sin(el))`` — i.e. East uses ``sin(az)``
  and North uses ``cos(az)``, matching the ADS-B geometry model in the research
  code.
* Phases are in radians internally; the API exposes degrees where a human reads them.

This module is **pure data** (standard library only) so configurations can be
serialised, versioned, diffed and shared without importing NumPy.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, asdict
from typing import Optional

SCHEMA_VERSION = 1
C_LIGHT = 299_792_458.0


# --------------------------------------------------------------------------- #
# Antennas & receivers
# --------------------------------------------------------------------------- #
@dataclass
class Antenna:
    """A single antenna element.

    ``pos`` is the phase-centre position (E, N, U) in metres. ``pc_offset`` is an
    additional direction-independent phase-centre offset (m) layered on top of
    ``pos`` so calibration experiments can perturb it without losing the nominal
    coordinate. ``pos_sigma`` is the 1-sigma physical coordinate uncertainty (m).
    """

    id: str
    pos: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])  # E,N,U (m)
    enabled: bool = True
    group: str = "A"                 # coherent-receiver group id (shared clock/LO)
    gain_dbi: float = 0.0
    pattern: str = "isotropic"       # isotropic | dipole_v | patch_up (cos^n)
    pattern_n: float = 1.0           # exponent for the patch/cos model
    polarization: str = "V"          # V | H | RHCP | LHCP (bookkeeping)
    pc_offset: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    pos_sigma: float = 0.0           # 1-sigma coordinate uncertainty (m)
    locked: bool = False             # UI: exclude from geometry optimisation

    def phase_centre(self) -> list[float]:
        return [self.pos[i] + self.pc_offset[i] for i in range(3)]


@dataclass
class ReceiverGroup:
    """A coherent receiver group. Antennas sharing a ``group`` share this LO/clock.

    ``coherent`` groups have a common phase reference (lag ~0, LO offset 0). An
    *independent* group (``coherent=False``) carries a free-running LO offset and
    phase noise — the physical reason a spare dongle cannot be software-synced.
    """

    id: str
    coherent: bool = True
    phase_offset_deg: float = 0.0    # fixed inter-channel hardware phase
    gain_db: float = 0.0             # channel gain mismatch vs reference
    timing_skew_ns: float = 0.0      # fractional sample timing skew
    lo_offset_hz: float = 0.0        # free-running LO offset (independent groups)
    phase_noise_deg: float = 0.0     # 1-sigma per-sample phase jitter
    iq_imbalance_db: float = 0.0     # amplitude IQ imbalance
    iq_phase_deg: float = 0.0        # quadrature phase error


# --------------------------------------------------------------------------- #
# Sources & trajectories
# --------------------------------------------------------------------------- #
@dataclass
class Source:
    """An RF source. Either a static ``(az,el,range)`` / ENU position, or a moving
    ``trajectory`` (list of ``[t_s, E, N, U]`` waypoints, linearly interpolated).
    A source carries its own carrier so collision/Doppler experiments can offset it.
    """

    id: str
    kind: str = "point"              # point | aircraft
    az_deg: float = 270.0            # used when trajectory is empty
    el_deg: float = 5.0
    range_m: float = 15_000.0
    power_dbm: float = -60.0
    carrier_offset_hz: float = 0.0   # transponder offset from the nominal carrier
    trajectory: list[list[float]] = field(default_factory=list)  # [[t,E,N,U],...]

    def position_enu(self, t_s: float = 0.0) -> list[float]:
        """ENU position (m) at time ``t_s``."""
        if self.trajectory:
            return _interp_traj(self.trajectory, t_s)
        az = math.radians(self.az_deg)
        el = math.radians(self.el_deg)
        r = self.range_m
        return [
            r * math.sin(az) * math.cos(el),
            r * math.cos(az) * math.cos(el),
            r * math.sin(el),
        ]


def _interp_traj(wp: list[list[float]], t: float) -> list[float]:
    if len(wp) == 1:
        return wp[0][1:4]
    if t <= wp[0][0]:
        return wp[0][1:4]
    if t >= wp[-1][0]:
        return wp[-1][1:4]
    for i in range(len(wp) - 1):
        t0, t1 = wp[i][0], wp[i + 1][0]
        if t0 <= t <= t1:
            f = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            return [wp[i][1 + k] + f * (wp[i + 1][1 + k] - wp[i][1 + k]) for k in range(3)]
    return wp[-1][1:4]


# --------------------------------------------------------------------------- #
# Propagation environment (reflectors)
# --------------------------------------------------------------------------- #
@dataclass
class Reflector:
    """A specular reflecting surface or point scatterer.

    ``kind``:
      * ``ground``        — infinite horizontal plane at height ``z0`` (m).
      * ``wall``          — finite vertical plane; ``normal`` horizontal.
      * ``rooftop``       — finite horizontal plane at height ``z0``.
      * ``finite_plane``  — finite plane with arbitrary ``normal`` and ``size``.
      * ``point``         — isotropic point scatterer at ``center``.

    ``gamma_amp``/``gamma_phase_deg`` are the (complex) reflection coefficient.
    ``size`` = [width, height] (m) of the finite surface; ``roughness`` (m RMS)
    attenuates the specular term via a Rayleigh roughness factor.
    """

    id: str
    kind: str = "ground"
    center: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    normal: list[float] = field(default_factory=lambda: [0.0, 0.0, 1.0])
    size: list[float] = field(default_factory=lambda: [50.0, 20.0])
    z0: float = 0.0
    gamma_amp: float = 0.3
    gamma_phase_deg: float = 180.0
    roughness_m: float = 0.0
    material: str = "custom"         # custom | water_fresh | water_sea | concrete | soil | metal
    pol: str = "V"                   # incident polarization for the Fresnel model (H | V)
    enabled: bool = True


# --------------------------------------------------------------------------- #
# Global models
# --------------------------------------------------------------------------- #
@dataclass
class NoiseModel:
    enabled: bool = True
    snr_db: float = 20.0             # per-channel reference SNR at the array
    thermal_only: bool = True


@dataclass
class Calibration:
    """Direction-independent + direction-dependent calibration error knobs used by
    the phase/calibration and localization labs."""

    const_phase_deg: float = 0.0
    baseline_err_m: float = 0.0      # isotropic baseline-length error
    dir_phase_l1_deg: float = 0.0    # amplitude of an ell=1 directional phase error
    dir_phase_az_deg: float = 0.0    # bearing of that directional error


@dataclass
class Scene:
    name: str = "untitled"
    schema_version: int = SCHEMA_VERSION
    carrier_hz: float = 1_090_000_000.0
    sample_rate_hz: float = 2_400_000.0
    bandwidth_hz: float = 2_400_000.0
    seed: int = 0
    antennas: list[Antenna] = field(default_factory=list)
    groups: list[ReceiverGroup] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    reflectors: list[Reflector] = field(default_factory=list)
    noise: NoiseModel = field(default_factory=NoiseModel)
    calibration: Calibration = field(default_factory=Calibration)
    notes: str = ""

    # -- derived quantities -------------------------------------------------- #
    @property
    def wavelength_m(self) -> float:
        return C_LIGHT / self.carrier_hz

    def enabled_antennas(self) -> list[Antenna]:
        return [a for a in self.antennas if a.enabled]

    def group(self, gid: str) -> ReceiverGroup:
        for g in self.groups:
            if g.id == gid:
                return g
        return ReceiverGroup(id=gid)  # default coherent group

    # -- (de)serialisation --------------------------------------------------- #
    def to_dict(self) -> dict:
        d = asdict(self)
        d["schema_version"] = SCHEMA_VERSION
        return d

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    @staticmethod
    def from_dict(d: dict) -> "Scene":
        d = _migrate(dict(d))
        return Scene(
            name=d.get("name", "untitled"),
            schema_version=d.get("schema_version", SCHEMA_VERSION),
            carrier_hz=float(d.get("carrier_hz", 1.09e9)),
            sample_rate_hz=float(d.get("sample_rate_hz", 2.4e6)),
            bandwidth_hz=float(d.get("bandwidth_hz", 2.4e6)),
            seed=int(d.get("seed", 0)),
            antennas=[Antenna(**a) for a in d.get("antennas", [])],
            groups=[ReceiverGroup(**g) for g in d.get("groups", [])],
            sources=[Source(**s) for s in d.get("sources", [])],
            reflectors=[Reflector(**r) for r in d.get("reflectors", [])],
            noise=NoiseModel(**d.get("noise", {})),
            calibration=Calibration(**d.get("calibration", {})),
            notes=d.get("notes", ""),
        )

    @staticmethod
    def from_json(s: str) -> "Scene":
        return Scene.from_dict(json.loads(s))


def _migrate(d: dict) -> dict:
    """Forward-migrate an older serialised scene to the current schema. Today this
    only backfills defaults; the hook exists so saved experiments keep loading as
    the schema evolves."""
    v = d.get("schema_version", 1)
    if v > SCHEMA_VERSION:
        raise ValueError(
            f"scene schema_version {v} is newer than this build ({SCHEMA_VERSION}); "
            "update sdr_studio."
        )
    return d
