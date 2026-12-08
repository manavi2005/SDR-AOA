# Technical report — SDR AoA platform audit & baseline experiments

Date 2026-10-21. Read-only audit (8-agent pass) + targeted baseline experiments against the
existing single capture. Companion docs: `00_inventory.md`, `01_questions_and_hypotheses.md`,
`findings.md`. All claims carry provenance; nothing here asserts real-world localization.

> **Update (2026-11):** the sample rate was later pinned to **~12.5 MHz** via the 19 kHz stereo
> pilot (`experiments/pin_fs_pilot.py`), refuting both the documented 5 MHz and the ~15 MHz
> assumption noted below; see `PANORAMA.md`. The raw inter-antenna phase is fs-independent and the
> bearings shift well under ~1° across the plausible 10–15 MHz range, so the AoA results are robust
> to the fs ambiguity (not strictly unaffected). Later HD-Radio ground-truth work is in `HD_GROUND_TRUTH.md`.

## What was done
- **Audit** (read-only) of code, data, phase math, the HD methodology, localization framing,
  and reproducibility, with an adversarial honesty pass. Key verified facts and every
  overclaim are in `00_inventory.md` and `findings.md`.
- **Experiment — pin the sample rate** (two methods on the raw IQ): a 200 kHz-raster fit
  (`experiments/pin_sample_rate.py`, inconclusive — biased to small fs) and a 19 kHz
  stereo-pilot / 19–38–57 kHz ladder test (`experiments/pin_fs_pilot.py`). **Result: the
  documented 5 MHz is REFUTED** (ranks lowest; its Nyquist can't hold the committed stations)
  and the true rate is **~10–15 MHz**, but 10 vs 12.5 vs 15 is not cleanly resolved — exact fs
  stays UNKNOWN pending recorded metadata.
- **Experiment — HD vs analog, re-run with a contamination guard**
  (`scripts/hd_vs_analog.py`, `capture02.sink`, 400 Welch windows). **Result: the earlier HD
  advantage is an artifact** — 0/7 "HD" detections are plausible IBOC; all are adjacent-channel
  leakage (one-sided sidebands, +2..+37 dB *above* the host carrier). See `findings.md §1`.
- **Minimum acceptance tests** (`tests/test_acceptance.py`, numpy-only): **7/7 pass** — plane-
  wave recovery, out-of-range→NaN, channel-swap sign, circular-vs-naive wrapped mean, pure-
  noise→no coherence, and resection good-vs-degenerate geometry.

## Commands run (reproducible, numpy-only)
```bash
python research/experiments/pin_sample_rate.py --iq data/sample.sink --windows 800
python scripts/hd_vs_analog.py --iq data/capture02.sink --from-csv output/real_nav_run.csv --windows 400
python tests/test_acceptance.py
```

## Baseline findings (supported)
1. **Analog correlation is content-dependent** (quiet program → worse inter-antenna
   coherence), 8/12 stations. Relative observation on one capture.
2. **The AoA math and conventions are correct and tested** (7/7). `d < λ/2` across the band
   (under-spaced ~0.25–0.30 λ → no aliasing, reduced angle sensitivity).
3. **Two coherent, distinct RX channels** are VERIFIED; a true 0.83 m two-antenna baseline is
   only REPORTED.

## Not supported (demoted to UNKNOWN / relative)
- HD being a cleaner bearing source (**artifact**).
- Any absolute AoA accuracy (no independent bearing ground truth).
- A "final receiver position" / real source localization (one stationary capture; correlated
  windows are not independent replicates; FM stations at one receiver are not independent
  intersections for one unknown emitter).

## Blockers (ranked)
1. **Sample rate**: documented 5 MHz REFUTED; true rate ~10–15 MHz, exact value UNKNOWN → absolute station IDs are provisional.
2. **No receiver GPS / baseline azimuth** → no true bearings, no absolute accuracy.
3. **One capture session** → no independent units, no localization geometry.
4. **Reproducibility** → committed artifacts are not a self-consistent set.

## Top 3 experiments next (all runnable today, no hardware)
1. **Nail the exact fs and re-derive station IDs.** The pilot method refuted 5 MHz and
   favors ~10–15 MHz but did not resolve 10 vs 12.5 vs 15; confirm against a cleaner stereo
   station / longer coherent integration, or simply record fs in capture metadata, then
   re-run station ID at the true rate (the whole analog/HD comparison depends on it). *P0.*
2. **Confidence track:** θ repeatability vs coherence with per-station (group-aware) splits;
   selective-risk / abstention curves. Strongest near-term real-data contribution.
3. **Localization simulator (SYNTHETIC):** seeded Monte-Carlo of bearings-only resection —
   error vs angular noise, receiver spacing, and geometry; degeneracy demos. (Degeneracy
   acceptance tests already pass.)

## First real-capture metadata protocol (the cheap fix for blocker #1–2)
Record, per capture, in a sidecar next to the `.sink`: **sample rate, center frequency,
antenna spacing, receiver GPS (lat/lon), and antenna baseline azimuth** (or align one antenna
due north and record that), plus timestamp and a file checksum. Add an antenna-swap capture
(to confirm the spatial baseline and phase sign) and, ideally, one surveyed known-bearing
source for the first absolute-accuracy check. Without these, results stay relative-only.

## Candidate portfolio pivots
- Honest **negative/methodology result**: "why inter-antenna coherence (esp. in contaminated
  adjacent-channel bands) does not imply bearing accuracy" — a reusable SDR-diagnostics story.
- **Confidence-aware AoA** with abstention (real-data, hardware-independent).
- **Bearings-only localization + observation-geometry/active-placement** in simulation.
