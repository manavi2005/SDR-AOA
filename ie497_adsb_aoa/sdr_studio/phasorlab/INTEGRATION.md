# PhasorLab 1090 — Integration & Architecture Decision

**Status:** Milestone-1 audit. These two source proposals (an architecture proposal + a wrapper proposal) are treated as *candidate specification*, not verified requirement. This document records what we will and will not adopt, and why.

---

## 1. Stack decision — REUSE, do not rewrite

the proposal proposes FastAPI + Vite + TypeScript + Three.js + WebAudio + Zustand + Apache Arrow/Parquet. **We reject the rewrite.** The existing SDR Studio stack already provides equivalent capability and is what everything here is built on:

| the proposal proposes | We already have | Decision |
|---|---|---|
| FastAPI backend | Python stdlib `http.server` in `sdr_studio/server.py` + `/api/*` routes | **Keep stdlib.** No new web framework. |
| Vite + TypeScript SPA | Vanilla ES modules in `static/js/` (`app.js`, `labs/*.js`, `ui.js`, `plot.js`) | **Keep vanilla ES.** No build step, no TS toolchain. |
| Zustand store | `scene.js` `Store` + `ctx` passed to every lab | **Keep `Store`.** |
| Three.js (new) | Already used (`three_scene.js`, `plot.js` `surface3d`/`balloon3d`) + MapLibre GL in explorer | **Keep.** |
| Arrow/Parquet mmap | Precomputed `static/data/*.json` + raw `.dat` IQ read by Python scripts | **Keep JSON caches.** Add new caches via reproducible `scripts/*.py`. |

**Rationale:** the wrapper proposal itself says *"Do not blindly adopt the proposed FastAPI, Vite, Zustand or TypeScript architecture if our current stack already provides equivalent functionality."* It does. A rewrite would be a team-months effort that discards working, verified labs.

## 2. Namespace

New audit + shared-engine artifacts live under `tools/sdr_studio/phasorlab/` (this folder). Interactive additions extend the existing `static/js/labs/` and `static/js/` modules in place. **No new repository. Nothing committed or pushed. `tools/` stays git-untracked.** Receiver coordinates stay out of all shared/published artifacts.

## 3. Shared engines → existing modules

the proposal lists 6 engines. They already map onto existing code; we extend, not duplicate:

1. **Immutable empirical replay** → `scripts/decode_capture.py` + `static/data/*.json`. Read-only; raw `.dat` never mutated.
2. **Coherent RF digital twin** → `scripts/adsb_*` synth controls + `metrology.js` client sims (correlated noise, combining gain, Allan dev). Extend for configurable carrier/FS/impairments. **Calibration ≠ validation** (see corrections).
3. **Array geometry & propagation** → `array.js` (3D designer) + `multipath.js`. Extend to arbitrary ENU, coherence groups, dynamic ambiguity surfaces.
4. **Spatial response & beamforming** → `beamforming.js` + `scripts/adsb_beam_response.py`. Already has Bartlett/MVDR/null; label measured vs model vs illustrative.
5. **Statistical inference & localization** → `localization.js` + `scripts/adsb_selfloc.py`, `blind_phase_loc.py`, `adsb_gauge_crosssession.py`. Cluster-robust, held-out, jackknife already present in the campaign scripts.
6. **Experiment/challenge system** → `discoveries.js` walkthrough + `observatory_game.js` + `detective.js`. Local JSON challenges only; no accounts/multiplayer.

## 4. What is GENUINELY NEW (the "do" list)

Everything else is already ALREADY/PARTIAL (see `FEATURE_INVENTORY.md`). The genuinely-new, high-value, honest additions — built on the existing stack — are:

1. **Dynamic ambiguity-cone engine** (`phasorlab/ambiguity.js` + a view) — compute the admissible integer phase branches *per observation* from measured phase, baseline, λ, and the admissible direction domain. **Not** the hardcoded "24" (correction C-SCI-1). This is the real evolution of the requested bearing-cone view.
2. **Failure Atlas** — an interactive gallery of our *real* negatives (unresolved ambiguity, cross-session phase instability, group-delay null, localization North-bias, RX3 fusion failure, retracted collision-recovery). Teaching tool, not decoration.
3. **Measurement-to-Physics trace** — click any on-screen number → raw measurement → processing → observable → estimator → uncertainty → viz, each step tagged from `CLAIM_REGISTRY.json`.
4. **Claim-registry provenance wiring** — on-screen numbers reference the registry status, so nothing reads as more certain than it is.

## 5. What we will NOT build (without more data/hardware)

- **RX3 third-receiver sync (E22)** — software sync was a **null result** this project. Synthetic demo only, clearly labeled; do not portray as solved.
- **Multi-band FM+ADS-B (E30)** — needs the FM captures wired in; and do **not** imply cross-frequency ambiguity resolution is automatic.
- **Meter-scale field localization (E16/C16)** — synthetic-twin only; the conditional CRLB is not an achievable field guarantee.
- **CPU/FPS benchmarks (C20)** — unverified; we measure end-to-end before claiming any FPS.

## 6. Honesty gates carried forward

- Nothing displayed as fact unless the registry supports it; the proposal's fabricated numbers (32,835 / 312 / ICC 0.955 / 25,214-as-total) are excluded.
- Every number tagged EMPIRICAL / DERIVED / SYNTHETIC / COUNTERFACTUAL / ILLUSTRATIVE / HYPOTHESIS.
- Synthetic ≠ empirical; calibration ≠ validation; a sharp peak ≠ global localization; conditional CRLB ≠ field accuracy.
