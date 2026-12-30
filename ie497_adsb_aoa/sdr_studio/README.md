# SDR Research Studio

An interactive, browser-based scientific workbench for coherent-SDR angle-of-arrival
research — a configurable **3D antenna-array designer**, a physically-grounded
**multipath & phase-error simulator**, and connected beamforming, receiver
self-localization and observability laboratories, all driven by **one shared scene**
and a validated NumPy/SciPy engine.

It is useful **with no raw recordings**: every tool runs on the physics engine and
synthetic traffic. It lives entirely under `tools/sdr_studio/` and does not touch
the research code in `ie497_adsb_aoa/` or `ie497_hls_sdr_aoa/`.

> Status: **initial release.** The six priority features are implemented and
> working; five further tools are stubbed against the same engine (see
> *Feature status* below). Nothing here is committed or deployed.

---

## One-command launch

No build step, no Node toolchain, no accounts, no API keys. Requires Python 3.9+
with **NumPy** and **SciPy** (already present in this repo's environment).

```bash
cd tools/sdr_studio
python3 -m sdr_studio          # → http://127.0.0.1:8777
```

Then open **http://127.0.0.1:8777** in a browser. (`./run.sh` does the same.)
Options: `python3 -m sdr_studio --host 0.0.0.0 --port 9000`.

The frontend libraries (Three.js, Plotly) are **vendored** under `static/vendor/`,
so the app runs fully offline.

### Validate the physics

```bash
python3 tests/test_engine.py   # 14 analytical checks → "14/14 checks passed"
```

---

## What's inside

| Tool | Status | What it does |
|---|---|---|
| ★ **Array Designer** | **working** | 3D scene with draggable antennas (shift-drag = vertical) or exact ENU entry; live aperture, baselines, measurement rank, spatial DOF, grating-lobe structure. 14 presets (ADS-B pair, half-wave, Vernier, L-array, planar, non-coplanar, nested, coprime, FM…). |
| ★ **Multipath Simulator** | **working** | Direct + specular reflections via the image-source method (finite-surface visibility + Rayleigh roughness); inter-channel phase, complex-plane phasor sum, frequency response, impulse response, sky-sweep phase bias, animated source. Levels 1–3. |
| **Beamforming Lab** | **working** | DAS / MRC / MVDR / ZF / EGC / MPDR beam patterns (polar + cut), null depth, white-noise gain, output SINR; ideal vs multipath-distorted (empirical) steering. |
| **Self-Localization** | **working** | Wrapped-phase receiver fix from known-position traffic; objective landscape, ambiguity peaks, Fisher/CRLB, baseline-length gauge curve, Monte-Carlo error distribution (background job). Structured-error → "precise but wrong" demo. |
| **Observability** | **working** | Jacobian SVD: singular values, condition number, near-gauge directions, parameter-correlation heatmap, dominant-gauge loadings. Shows the baseline↔directional-phase degeneracy. |
| **ADS-B Waveform** | **working** | Mode-S extended-squitter waveform (8 µs preamble + 112 PPM bits) at any sample rate; overlap a 2nd transmitter, preamble correlator, CRC-exact decode. Drop to 2.4 MSPS and watch the CRC break. |
| **Weak-Signal Lab** | **working** | Carrier-assisted coherent-detection ROC + Pd-vs-SNR with honest controls (wrong-carrier incoherent, random-time at chance); coherent processing gain, sinc(Δf·T) penalty. |
| **Recording Explorer** | **working** | Replay a real ADS-B capture on a **2D map** or a **3D satellite+buildings** view: real aircraft as plane icons / 3D models at altitude, bearing cones (array resolution), flight-track overlay, altitude legend, click-to-follow (heading-locked). Also a synthetic traffic mode. Recording-agnostic — see below. |
| **Experiment Planner** | **working** | Score candidate array geometries on identical traffic — aperture, rank, condition #, localization error — ranked scorecard, click a row to load it everywhere. |
| **Results Atlas** | **working** | Searchable, status-tagged catalog of the project's findings; each card loads the array + lab (and its parameters) that reproduce it. |

The **shared scene** (antennas, receiver groups, sources/trajectories, reflectors,
carrier/sample-rate/bandwidth, calibration, noise, seed) flows through every lab:
change the geometry in the Array Designer and the beam pattern, localization and
observability all update. Save / load / export experiments from the top bar.

### Recordings (recording-agnostic)

The Recording Explorer auto-discovers any decoded capture in `static/data/`. To add
a new recording, decode its raw IQ once — no app changes, no reconfiguration:

```bash
python3 scripts/decode_capture.py \
    --iq /path/to/rx1.dat --iformat SC16Q11 --fs 2.4 \
    --lat 41.8825 --lon -87.6441 --name mycapture --title "My capture · City"
```

It runs dump1090 (demod) + pyModeS (DF17 CPR positions, callsigns), writes
`static/data/mycapture.json`, and the recording appears in the Explorer's picker
automatically — the map re-centres on that recording's receiver. Requires
`dump1090-fa` on PATH (or `--dump1090 <path>`) and `pyModeS`.

Each recording JSON is pure derived metadata (per-aircraft lat/lon/alt + az/el/range
tracks) — no raw IQ — so it is small and shareable. The **bearing cones** draw the
geometric direction to each aircraft (from its decoded position) with the wedge width
set to the array's own ±4.8° resolution at 12 λ; they illustrate how finely the
coherent 2-channel pair resolves direction, and are **not** a phase-measured AoA.

### Screenshots

`docs/screenshots/` — the Array Designer (3D geometry), Multipath Simulator,
Beamforming Lab (polar pattern + SINR), and Self-Localization (objective landscape,
traffic sky, baseline gauge), captured from the running app.

---

## Architecture

```
tools/sdr_studio/
├── sdr_studio/              # Python package
│   ├── engine/              # pure NumPy/SciPy — no I/O, no rendering
│   │   ├── scene.py         #   shared Scene schema (+ versioned (de)serialisation)
│   │   ├── geometry.py      #   steering (far-field + finite-range), baselines, rank, grating lobes
│   │   ├── propagation.py   #   image-source multipath, channel, freq/impulse response
│   │   ├── beamforming.py   #   DAS/MRC/MVDR/ZF/EGC/MPDR, patterns, SINR, nulls
│   │   ├── localization.py  #   wrapped-phase fix, Fisher/CRLB, gauge demo
│   │   ├── observability.py #   Jacobian SVD, conditioning, gauge analysis
│   │   └── presets.py       #   array & scene library
│   ├── server.py            # stdlib http.server: JSON API + static files + jobs
│   └── __main__.py          # `python -m sdr_studio`
├── static/                  # frontend (ES modules, no build step)
│   ├── index.html, css/, vendor/ (three.js, plotly)
│   └── js/                  # scene store, three_scene, plot, labs/*
├── tests/test_engine.py     # analytical validation (runs standalone or via pytest)
├── experiments/             # saved experiments (JSON; created at runtime)
└── docs/                    # quick-start + architecture notes
```

**Separation of concerns.** The engine is pure numerics — importable and testable
on its own (`from sdr_studio.engine import geometry, propagation, …`). The server
is a thin JSON wrapper. The frontend holds no physics; it posts a scene and renders
the numbers the engine returns. Reusable simulation logic is independent of any
recording; measured-data adapters (planned) are kept separate, and there are **no
hardcoded local recording paths** — the app runs on synthetic data by default.

### Conventions (fixed everywhere)
* ENU metres, `+x=East +y=North +z=Up`; azimuth clockwise from North; elevation
  above horizon. `u = (sin az cos el, cos az cos el, sin el)`.
* Far-field inter-antenna phase `dphi = (2π/λ) · b·u`; finite-range uses true path
  lengths and reduces to far-field as range→∞ (tested).

---

## Scientific validation

`tests/test_engine.py` checks every load-bearing result against a closed form or a
controlled ground truth (14/14 passing):

* unit-vector/azimuth convention; far-field inter-antenna phase (`k·λ/2 = π`);
  finite-range → far-field limit; grating-lobe count/spacing; measurement rank
  (line/planar/non-coplanar = 1/2/3).
* free-space direct phase `= −k r`; **two-ray ground reflection** excess delay vs
  the analytic image-source value; finite-surface visibility rejection.
* **MRC** combining gain `= 10log₁₀N`; **ZF** exact interferer null + distortionless
  desired.
* localization recovers the receiver with no error/noise; **structured error biases
  the fix while the CRLB stays small** (the "precise but wrong" result); the
  collinear array is severely ill-conditioned and a non-coplanar array breaks it;
  scene JSON round-trips.

Each modelling level labels its assumptions in the UI; the engine never presents a
ray model as a full-wave solver, and simulations are labelled as simulations.

### Honesty guards (shared with the research project)
* Blind estimators grid-search the prior box — they never use the true receiver
  coordinate to initialise.
* The ~90 m single-reflector bias from the ADS-B campaign is **not** treated as a
  universal multipath bound; multipath magnitude is whatever the configured scene
  produces.
* Thermal CRLB is shown alongside the actual (bias-inclusive) error so the gap is
  visible, not hidden.

---

## Performance

* The engine is vectorised NumPy; geometry/propagation/beamforming responses are
  sub-millisecond to a few ms. The localization objective landscape is a bounded
  grid of cheap evaluations (interactive).
* The one genuinely expensive task (Monte-Carlo localization) runs as a background
  job with progress + cancellation.
* No raw IQ is loaded; measured-data adapters (planned) will memory-map / index
  rather than read whole recordings, and will not run many IQ-heavy workers at once.

---

## Feature status (honest)

**Implemented & verified:** shared scene + engine (geometry, propagation,
beamforming, localization, observability) with 14 analytical tests; 3D Array
Designer (drag + numeric edit, presets, live geometry); Multipath Simulator (levels
1–3, rays, phasor, freq/impulse/sky); Beamforming Lab; Self-Localization (landscape,
Fisher, gauge, Monte-Carlo); Observability; experiment save/load/export; one-command
launch; offline vendored frontend.

**Partial / rough edges:** 3D camera framing is heuristic (far objects can need a
manual zoom); dragging edits E/N (shift = Up) but not arbitrary constrained axes;
side-by-side A/B scene comparison and lock-and-optimise are not yet in the UI
(geometry lock flags exist).

**Not implemented (stubbed against the engine):** ADS-B waveform/collision lab,
weak-signal detection lab, recording explorer (measured-data adapters), hardware
experiment planner, results atlas; Level-4 diffuse scattering; LCMV multi-constraint
UI; comments/notes on saved experiments.

See `docs/` for the quick-start and architecture notes.
