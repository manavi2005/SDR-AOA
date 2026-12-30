"""SDR Research Studio — an interactive scientific workbench for coherent-SDR
angle-of-arrival research (antenna-array design, multipath/phase-error simulation,
beamforming, receiver self-localization, observability).

The package is split into a pure-NumPy numerical ``engine`` (no I/O, no rendering)
and a thin stdlib HTTP ``server`` that exposes the engine as a JSON API and serves
the static Three.js/Plotly frontend. Everything is driven by one shared ``Scene``
(see :mod:`sdr_studio.engine.scene`) so the same physical configuration flows
through every laboratory.

Launch:  ``python -m sdr_studio``  (from the ``tools/sdr_studio`` directory)
"""

__version__ = "0.1.0"
SCHEMA_VERSION = 1

# Physical constant used throughout (speed of light, m/s).
C_LIGHT = 299_792_458.0
