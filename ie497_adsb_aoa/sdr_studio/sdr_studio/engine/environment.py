"""Georeferenced 3D RF environment import (WS1).

Turns real-world geodata — building footprints, water bodies, terrain — into the
same :class:`~sdr_studio.engine.scene.Reflector` objects the propagation engine
already understands, so a real Chicago block can be dropped straight into the
multipath / localization simulators.

Design goals (per the campaign spec):

* **Hardware/engine-agnostic.** Pure NumPy + stdlib; no network required at run
  time — bundled GeoJSON under ``static/data/environments`` makes it work offline.
* **Extensible.** New geodata sources (e.g. a future photogrammetric 3D building
  reconstruction) register a loader via :func:`register_environment_loader` and are
  usable everywhere without touching the simulator. The loader contract is a single
  function ``(receiver_latlon, **opts) -> list[Reflector]``.
* **Honest simplifications, stated.** A footprint + height becomes first-order
  *specular vertical facades* (the illuminated faces only) plus an optional flat
  roof; it is NOT a full-wave or ray-traced solution, and curved/sloped surfaces,
  windows, and inter-building bounces are not modelled. Water is a single horizontal
  Fresnel plane. These are declared in each reflector's ``id`` and in the summary.
"""
from __future__ import annotations

import json
import math
import os
from typing import Callable

import numpy as np

from .scene import Reflector

# WGS-84 mean radius for the local-tangent (equirectangular) approximation. Good to
# well under a metre over the few-km neighbourhoods we import.
_R_EARTH = 6_371_000.0

# Directory holding bundled environments (…/static/data/environments).
_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                         "static", "data", "environments")


def latlon_to_enu(lat: float, lon: float, lat0: float, lon0: float) -> tuple[float, float]:
    """Local East/North metres of (lat,lon) relative to the origin (lat0,lon0)."""
    e = math.radians(lon - lon0) * math.cos(math.radians(lat0)) * _R_EARTH
    n = math.radians(lat - lat0) * _R_EARTH
    return e, n


def _ring_enu(ring, lat0, lon0):
    return [latlon_to_enu(p[1], p[0], lat0, lon0) for p in ring]   # GeoJSON is [lon,lat]


def _centroid(pts):
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def buildings_to_reflectors(geojson: dict, receiver_latlon, *, max_buildings: int = 60,
                            max_range_m: float = 600.0, max_reflectors: int = 48,
                            material: str = "concrete", with_roofs: bool = False) -> list[Reflector]:
    """Convert building-footprint GeoJSON into specular vertical-facade reflectors.

    Only the facades whose outward normal faces the receiver (the illuminated faces)
    are emitted, and only for the nearest ``max_buildings`` within ``max_range_m``;
    the total is capped at ``max_reflectors`` (nearest-first) so per-frame cost stays
    bounded on a 24 GB machine. Heights come from each feature's ``h`` property (m).
    """
    lat0, lon0 = receiver_latlon
    feats = geojson.get("features", [])
    # rank buildings by centroid distance to the receiver (origin)
    ranked = []
    for f in feats:
        geom = f.get("geometry", {})
        if geom.get("type") != "Polygon" or not geom.get("coordinates"):
            continue
        ring = _ring_enu(geom["coordinates"][0], lat0, lon0)
        if len(ring) < 4:
            continue
        cx, cy = _centroid(ring)
        d = math.hypot(cx, cy)
        if d > max_range_m:
            continue
        h = float(f.get("properties", {}).get("h", 10.0) or 10.0)
        ranked.append((d, ring, h, f.get("properties", {}).get("name", "")))
    ranked.sort(key=lambda r: r[0])
    ranked = ranked[:max_buildings]

    refl: list[Reflector] = []
    for bi, (d, ring, h, name) in enumerate(ranked):
        for ei in range(len(ring) - 1):
            a = np.array(ring[ei]); b = np.array(ring[ei + 1])
            edge = b - a
            L = float(np.linalg.norm(edge))
            if L < 2.0:                                  # skip tiny edges
                continue
            mid = (a + b) / 2.0
            # outward horizontal normal (both candidates; pick the one facing away from
            # the footprint centroid, i.e. outward)
            nrm = np.array([edge[1], -edge[0]]) / L
            cx, cy = _centroid(ring)
            if np.dot(nrm, mid - np.array([cx, cy])) < 0:
                nrm = -nrm
            # keep only illuminated facades: outward normal must face the receiver (origin)
            if np.dot(nrm, -mid) <= 0:
                continue
            refl.append(Reflector(
                id=f"bldg{bi}_f{ei}", kind="finite_plane",
                center=[float(mid[0]), float(mid[1]), h / 2.0],
                normal=[float(nrm[0]), float(nrm[1]), 0.0],
                size=[L, h], material=material, pol="V", roughness_m=0.02))
            if len(refl) >= max_reflectors:
                return refl
        if with_roofs:
            cx, cy = _centroid(ring)
            # bounding size of the footprint for a flat roof plane
            w = max(p[0] for p in ring) - min(p[0] for p in ring)
            dep = max(p[1] for p in ring) - min(p[1] for p in ring)
            refl.append(Reflector(id=f"bldg{bi}_roof", kind="rooftop", z0=h,
                                  center=[cx, cy, h], size=[max(w, 2), max(dep, 2)],
                                  material=material, pol="V", roughness_m=0.03))
            if len(refl) >= max_reflectors:
                return refl
    return refl


def water_reflector(bearing_deg: float = 90.0, distance_m: float = 2500.0,
                    water_level_m: float = -10.0, extent_m: float = 9000.0,
                    material: str = "water_fresh") -> Reflector:
    """A single horizontal Fresnel water plane (e.g. Lake Michigan) centred at
    ``distance_m`` along ``bearing_deg`` (clockwise from North), ``water_level_m``
    below the antennas."""
    br = math.radians(bearing_deg)
    e = distance_m * math.sin(br); n = distance_m * math.cos(br)
    return Reflector(id="water", kind="rooftop", z0=water_level_m,
                     center=[e, n, water_level_m], size=[extent_m, extent_m],
                     material=material, pol="V", roughness_m=0.08)


# --------------------------------------------------------------------------- #
# Extensible loader registry — future geodata sources plug in here.
# --------------------------------------------------------------------------- #
ENVIRONMENT_LOADERS: dict[str, Callable] = {}


def register_environment_loader(name: str, loader: Callable) -> None:
    """Register a geodata source. ``loader(receiver_latlon, **opts) -> list[Reflector]``.

    This is the single extension point for new environments — e.g. a photogrammetric
    3D building reconstruction can register here and immediately be usable in every
    lab, with no change to the simulator."""
    ENVIRONMENT_LOADERS[name] = loader


def _load_bundled_geojson(filename: str) -> dict:
    with open(os.path.join(_DATA_DIR, filename), "r") as fh:
        return json.load(fh)


def _chicago_west_loop(receiver_latlon=None, *, buildings=True, water=True, **opts):
    """Bundled real environment: OSM building footprints within ~700 m of the West-Loop
    receiver (+ the Lake Michigan water plane to the east). Offline-ready."""
    gj = _load_bundled_geojson("chicago_near_rx.geojson")
    rx = receiver_latlon or (gj.get("receiver", {}).get("lat", 41.88279),
                             gj.get("receiver", {}).get("lon", -87.64671))
    out: list[Reflector] = []
    if buildings:
        out += buildings_to_reflectors(gj, rx, **{k: v for k, v in opts.items()
                                                  if k in ("max_buildings", "max_range_m",
                                                           "max_reflectors", "with_roofs")})
    if water:
        # Receiver is a West-Loop high-rise (~95 m up); Lake Michigan is ~3.5 km E/ENE
        # and ~99 m below a high floor.
        out.append(water_reflector(bearing_deg=95.0, distance_m=3500.0, water_level_m=-99.0))
    return out


register_environment_loader("chicago_west_loop", _chicago_west_loop)


def list_environments() -> list[dict]:
    return [{"key": "chicago_west_loop",
             "name": "Chicago West Loop · Skybridge high-rise (real OSM buildings + Lake Michigan)",
             "bundled": True}]


def load_environment(name: str, receiver_latlon=None, **opts) -> list[Reflector]:
    """Return the reflectors for a registered environment."""
    if name not in ENVIRONMENT_LOADERS:
        raise KeyError(f"unknown environment '{name}' (have {list(ENVIRONMENT_LOADERS)})")
    return ENVIRONMENT_LOADERS[name](receiver_latlon, **opts)
