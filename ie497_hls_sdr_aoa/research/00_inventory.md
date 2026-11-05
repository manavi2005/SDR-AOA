# 00 — Repository & data inventory

Read-only audit (2026-10-21), verified against code and bounded smoke tests on the real
captures. Provenance: **VERIFIED** (from code / recorded metadata / direct measurement),
**REPORTED** (from notes/README/flowgraph), **ASSUMED**, **UNKNOWN**.

## Code map (VERIFIED)

| Stage | Location |
|---|---|
| Entry / 2-pass pipeline | `src/analyze_multistation_aoa.cpp:main` (usage: `<file> <fs> <rf_center> <spacing> <windows> <top_n>`; run from `build/`, hardcoded `../data`,`../output`) |
| IQ de-interleave | `main` (rx0=buffer[2i], rx1=buffer[2i+1]); also `src/gr_complex_sink_reader.cpp` |
| FFT (radix-2, 8192, **no window**) | `src/fft.cpp:fft_inplace` |
| Peak detection (positive half only) | `detect_peaks` (scans bins `1..N/2`; **sub-center stations invisible**) |
| FM-grid snap | `generate_fm_channels` + `snap_to_nearest_channel` |
| FCC metadata + trust gate | `load_station_metadata`; `trusted = metadata_found && use_for_aoa && !has_repeaters` |
| Cross-spectrum phase | `compute_band_phase` (`cross=v1·conj(v0)`, `dphi=arg(Σ)`; **magnitude-weighted phasor sum, not coherence**) |
| Calibration (PASS-1) | `main` — **plain arithmetic mean of wrapped phases** (not circular); assumes strongest station ≈ broadside |
| AoA | `theta = asin(dphi·λ/(2π·d))`; `|x|>1 → NaN` |
| Time-domain refine (FIR+decimate xspec) | `compute_cross_spectrum_phase` (gated; only WERV-FM passed on the real run) |
| Fusion/smoothing | per-window weighted mean + EMA — **`fused_theta` printed only, never written to CSV**; per-station EMA uses function-static state (order-dependent) |
| HLS / golden | `src/golden.cpp`, `hls/aoa_top.cpp` — a **simpler single-peak N=1024** estimator (≠ the production `compute_band_phase`); **C-sim compiled historically, NOT synthesized** (no project/reports; `cosim` commented out) |
| Python analysis layer (commit d22b7c9) | `scripts/simulate_aoa.py` (emit-iq/sweep/music/aperture), `navigate_without_gps.py` (validate/fix/resolve/selfcal), `multipath_probe.py`, `hd_vs_analog.py`, `fetch_fcc_fm.py` (ERP selection) |

## Data catalog

| File | Size | Format | Provenance |
|---|---|---|---|
| `data/capture02.sink` | 9.9 GB | 2-ch interleaved complex64, LE | format **VERIFIED**; git-ignored |
| `data/sample.sink` | 200 MB | **byte-prefix of capture02** (same session) | **VERIFIED**; git-ignored |
| `data/shortcapture_100mHz.iq` | 8.8 MB | **single-channel RTL-SDR CU8** (uint8 I/Q), 100 MHz / 2.048 MSPS | **VERIFIED**; git-tracked |
| `data/sim_aoa.iq` | 2.5 MB | synthetic 2-ch complex64 (simulate_aoa) | **VERIFIED**; git-ignored |
| `data/chicago_fm_station_metadata*.csv` (×3) | 23 KB | FCC metadata (current, `.bak`, `_erp`) — **different reference points → different bearings** | **VERIFIED** |
| `data/fmq.kml` | 17 KB | FCC FM Query KML | **VERIFIED** |

## Capture parameters

| Quantity | Value | Provenance |
|---|---|---|
| Channels | 2, coherent & distinct (cross-spectrum \|ρ\|≈0.6–0.74) | **VERIFIED** (rules out single-tuner / duplicate) |
| Two spatially-separated antennas, 0.8318 m baseline | — | **REPORTED** (a splitter / fixed cable offset looks identical; needs antenna-swap or known-bearing source) |
| Center frequency | 95.5 MHz | **REPORTED** (flowgraph/MATLAB/README) |
| Antenna spacing | 0.8318 m (32.75″), `d/λ≈0.25–0.30`, under-spaced, no aliasing | spacing **VERIFIED** in code; physical measurement **REPORTED** |
| Sample rate | 5 MHz (docs) vs ~15 MHz (implied by committed CSVs) | **UNKNOWN** — empirical pin inconclusive; ~15 MHz favored |
| Receiver GPS location | — | **UNKNOWN** (placeholder downtown-Chicago refs only) |
| Antenna baseline azimuth | — | **UNKNOWN** (fit or assumed) |
| Independent capture sessions | **1** (sample.sink ⊂ capture02) | **VERIFIED** — windows are correlated, not independent replicates |

## Signal quality (VERIFIED, bounded smoke test)
No clipping (peak ≈ 10% of full scale — low fill reduces effective SNR); small DC offset
(≪ std, and lowest 10 bins ignored anyway); minor IQ imbalance (amp ratio ≈0.98–1.01,
corr(I,Q)≈0). No gross impairment.

## Reproducibility status
- Committed output artifacts are **not a self-consistent set** (stale 31-col CSV ≠ current
  38-col code; matching run git-ignored; plots vs summary from different runs).
- No recorded CLI, seed, checksum, or commit pin for any headline number.
- Build artifacts (`build/`, `output/*` binaries) are git-tracked and should be ignored.

## Top blockers (ranked)
1. **Sample rate UNKNOWN** → station identities (and the whole analog/HD comparison) rest on
   an unverified ≈3× factor. *Highest priority.*
2. **No independent bearing ground truth** (no receiver GPS/orientation) → no absolute AoA
   accuracy possible; only relative/repeatability.
3. **One capture session** → no independent experimental units; no real localization geometry.
4. **Reproducibility**: regenerate a self-consistent artifact set from one recorded command.
