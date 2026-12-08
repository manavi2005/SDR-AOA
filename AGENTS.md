# AGENTS.md

Orientation for AI coding agents (and humans) working in this repository. Keep it
accurate — update it when the layout or the invariants below change.

## What this project is

A two-channel, FFT-based **Angle-of-Arrival (AoA)** estimator for FM broadcast signals,
built toward **GPS-independent RF localization**. A C++ pipeline is the main path (with a
CPU golden reference and an HLS/FPGA kernel); Python and MATLAB provide simulation,
validation, and analysis. The physical input is a dual-channel coherent SDR capture of the
Chicago FM band.

## Where to work

- The project lives in **`ie497_hls_sdr_aoa/`**. Run build/pipeline commands from there.
- **`README.md`** (repo root) is the detailed, user-facing reference — exact commands, tool
  docs, and metadata pipeline. This file is the short agent orientation; defer to the README
  for commands and to **`research/`** for findings.

## Layout (orientation)

- `src/` — C++ pipeline; `analyze_multistation_aoa.cpp` is the main entry point.
- `hls/` — Vitis/Vivado HLS kernel + testbench (optional; CMake skips it when Xilinx headers are absent).
- `scripts/` — Python/MATLAB tooling (FCC import, simulation, GPS-free positioning, HD-Radio probes, plotting).
- `matlab/` — raw-IQ debug pipeline.
- `research/` — provenance-tagged analysis, findings, and figures.
- `tests/test_acceptance.py` — AoA-convention and honesty-guard acceptance tests.
- `data/`, `output/` — captures/metadata in, results/plots out. Large `.sink` / `.iq` captures are gitignored.

## Build & run (summary — full detail in the README)

```bash
cd ie497_hls_sdr_aoa
mkdir -p build && cd build && cmake .. && cmake --build .

# main pipeline: args are <capture> <sample_rate_hz> <center_hz> <baseline_m> <windows> <n_stations>
../output/analyze_multistation_aoa ../data/capture02.sink 12500000 95500000 0.8318 100 10
python ../scripts/plot_multistation_aoa.py
```

Python tooling needs `numpy` / `pandas` / `matplotlib` (the HD decode attempt also needs
`scipy` plus an external `nrsc5` build). The HLS testbench needs a Xilinx toolchain; the CPU
pipeline builds without one.

## Measurement invariants — do not silently change these

- **Array baseline:** `d = 0.8318 m` (32.75 in). **Capture center:** 95.5 MHz.
- **Sample rate:** pinned to **~12.5 MHz** via the 19 kHz FM stereo pilot (`research/PANORAMA.md`).
  Older `5e6` / `15e6` values in historical notes are superseded (5 MHz is refuted). The raw
  inter-antenna phase is fs-independent; because `fs` only relabels the absolute frequency in the
  bearing formula, bearings shift well under ~1° across the plausible 10–15 MHz range — **robust
  to** the exact rate, not strictly independent of it.
- **Bearings are RELATIVE / UNCALIBRATED.** An unknown inter-channel phase offset re-rolls on
  every retune or gain change, so the estimate `theta` is a broadside angle, not a compass
  bearing, until it is calibrated against known transmitter geometry. Never present raw `theta`
  as an absolute direction.
- **AoA model:** `theta = asin(dphi * c / (2*pi*f*d))`, with `dphi = arg(<X1 * conj(X0)>)`. At
  FM the array is under-spaced (`d/lambda ~ 0.27`): no cycle ambiguity, but a left/right
  **mirror ambiguity** that needs a 3rd antenna or known geometry to resolve.

## HD Radio ground truth (current status)

- **VERIFIED:** an NRSC-5 self-report for WLIT 93.9 (facility 70042, 41.8787 / −87.6356) matches
  this project's FCC metadata for facility 70042 to **~24 m** — HD carries per-station identity
  plus a transmitter-accurate position, exactly the ground truth the AoA work lacks. See
  `research/HD_GROUND_TRUTH.md`, figure `research/figures/hd_match.png`.
- **NEGATIVE (controlled):** HD cannot be decoded from `capture02.sink` — ~150 attempts across
  stations, spectral orientations, an fs grid, and coherent two-antenna combining, with zero
  sync, while positive and pipeline controls both pass. SNR-limited (digital ~20–40 dB under the
  analog on this wideband survey capture), not a tooling issue. Decoding coordinates end-to-end
  needs a dedicated, higher-gain, single-station capture.
- IBOC presence from the PSD alone is adjacent-channel-contaminated and inconclusive; the
  decoder-in-the-loop test is the authoritative one.

## Working conventions

- **Honesty first.** Every claim in `research/` is tagged by provenance —
  **VERIFIED / REPORTED / ASSUMED / UNKNOWN**. Negative results and retractions are recorded,
  not quietly dropped. Match this: never upgrade an assumption to a fact, and when a result is
  walked back, say so explicitly.
- Keep station labels, sample rate, and center frequency marked **PROVISIONAL** where the code
  and notes do.
- Prefer self-contained analysis scripts (numpy/matplotlib) that do not mutate the C++ pipeline.
- Do not commit large captures or regenerable build output (see `.gitignore`).
