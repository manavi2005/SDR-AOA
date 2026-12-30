# SDR Studio — RF Playground

An interactive scientific playground for radio interferometry, antenna arrays, signal
processing and receiver metrology, built on the existing SDR Studio. Everything runs
locally; no GPU, cloud, or paid API. Nothing here is committed or pushed.

## Launch

```bash
cd tools/sdr_studio
python3 -m sdr_studio          # → http://127.0.0.1:8777   (./run.sh does the same)
```

The engine is a local Python stdlib HTTP server (CPU only). Labs in the **static-safe**
set (the whole INSTRUMENT / LEARN group + the observatory, wave-physics and game labs)
also run with the engine off — they read `static/data/*.json` + client-side math.

## Automated tests

```bash
node scripts/selftest.mjs                 # 111 limiting-case + data-invariant checks (all pass)
python3 -c "import tests.test_engine as t, inspect; [f() for n,f in inspect.getmembers(t,inspect.isfunction) if n.startswith('test')]"   # 16 engine tests
python3 scripts/make_metrology_json.py    # regenerate the verified-findings data (reproducible)
```

Every lab that simulates a quantitative model registers limiting-case self-tests
(`provenance.registerSelfTest`); each lab header has a clickable **✓ validation tests**
chip that runs them live in the browser. `scripts/selftest.mjs` runs all of them headless.

## Feature status

| Spec | Experience | Status | Notes |
|---|---|---|---|
| §3 | Premium observatory design system | **complete** | extended with provenance chips, self-test chips, nav sections, immersive fullscreen |
| §4 | The Invisible RF World (observatory) | **complete** | `explorer`: 2D map, 3D Chicago, first-person Lab View, approx-pose AR, synthetic mode, click-aircraft observables, conflict monitor, timeline |
| §5 | **Instrument Metrology Lab** | **complete (new)** | `metrology`: Noise-Coupling Explorer, Oscillator Observatory, Coherence Lab, Virtual Spectrum Analyzer |
| §6 | **Information Universe** | **complete (new)** | `infouniverse`: 25k→137→~13 collapse animation, budget knobs, uncertainty ellipse, redundant-vs-complementary |
| §7 | Build Your Own Interferometer | **complete** | `array`: drag antennas in 3D, geometry presets, 3D array factor |
| §8 | **Wave Physics Playground** | **complete (new)** | `wavephysics`: animated wavefronts + phasors + aliasing, pause/step, simple/advanced |
| §9 | **RF Detective** | **complete (new)** | `detective`: 6 diagnosis scenarios, randomized ground truth, measurement tools, commit-then-feedback, honesty-rewarding scoring |
| §10 | **Design an Observatory** | **complete (new)** | `observatory_game`: resource budget, transparent scoring equations, cooperative sources only |
| §11 | **Research Atlas** | **complete (upgraded)** | `atlas`: research-arc timeline (hypothesis → corrected → confidence) + findings browser; negatives/corrections first-class |
| §12 | **Guided Tours** | **complete (new)** | `tours`: 6 walkthroughs that drive the live labs; take control at any step |
| §13 | Architecture / provenance | **complete** | `provenance.js` (5 truth-kinds), `findings.js` (single source of truth), reproducible `metrology.json`, static-safe offline |
| §14 | Scientific validation | **complete** | 111 automated self-tests (all pass), live self-test chips per lab, independent audit of each new lab |
| §4 | Live SDR streaming | **deferred (honest)** | architecture hook only; the control is disabled and labelled "not yet implemented" — recorded-IQ playback is clearly marked |
| §4 | AR camera pose | **partial (honest)** | approximate pose, no camera intrinsics; labelled as such (see `CALIBRATION.md`) |
| §16 | Cinematic demo + walkthrough recordings | **deferred** | require a focused browser window to screen-record; blocked this session by window focus (the app was throttled while unfocused). Reproducible once the window is active. |

## PhasorLab immersive flagships (Three.js)

Near-fullscreen, direct-manipulation 3D scenes on a shared immersive world framework
(`phasorlab/scene3d.js`). Each runs on a **pure, node-tested engine** (so the science is
verifiable headless) with the scene as the presentation layer; every surface carries
provenance chips and a cinematic fullscreen mode.

| ID | Flagship | Engine (self-tested) | What you do |
|---|---|---|---|
| `cathedral` | **Grating-Cone Cathedral** | `phasorlab/ambiguity.js` | Orbit the 3D ambiguity cones; slide the baseline and watch the grating comb grow/shrink. |
| `antenna3d` | **Antenna Builder (C)** | `phasorlab/arrayfactor.js` | Drag antennas on a rooftop; the radiation lobe + ambiguity cones reshape live (λ/2 → 1 lobe, 12λ → grating comb). |
| `invsky` | **Invisible Sky (A)** | real `dec8/dec14.json` | Real recorded aircraft drift through the airspace; select one, follow its signal to the array, dive into its measured burst phasor. |
| `insidesignal` | **Inside the Signal (D)** | `phasorlab/signalphys.js` | An IQ scope: drag the amber channel-2 phasor to set Δφ; crank noise ρ→0.18 and watch combining gain fall from +3 dB. Covariance / coherence / noise-correlation HUD; synthetic IQ, measured ρ reference. |
| `infocosmos` | **Information Cosmos (E)** | `phasorlab/infophys.js` | Scrub the collapse: 25,214 bursts → 124 aircraft (a colored galaxy) → 13 independent-look orbs. A sector dial regrows the looks (13→55) — the geometry fix. |
| `detectivegame` | **RF Detective: Play (F)** | `phasorlab/cases.js` | Diagnose the misbehaving receiver: spend an experiment budget, read the evidence, name the fault or abstain. Scoring rewards an honest "insufficient" over a confident wrong guess. |

Pure-engine self-tests live in `scripts/selftest.mjs` (signalphys 11, infophys 12, cases 23, arrayfactor 5, + ambiguity in `ambiguity.js`); the Three.js scenes themselves are verified by headless-Chrome screenshots (software GL), since a bare `three` import can't load in the node harness.

## Scientific-honesty model (§13)

Five provenance tags are used throughout and shown as chips:

- **REAL** — measured directly from the recorded IQ / decoded messages.
- **DERIVED** — computed from measured quantities (an estimate, e.g. isolation dB = −20·log₁₀|ρ|).
- **SYNTHETIC** — a controlled client-side simulation / positive-or-negative control.
- **THEORY** — a closed-form / model prediction (CRLB, thermal model, scoring equations).
- **ILLUSTRATIVE** — a visual effect that communicates a process, not a measurement.

Rules enforced (and independently audited):

- Real finding numbers come **only** from `data/metrology.json` (baked verbatim from the
  campaign's verified result files by `scripts/make_metrology_json.py`); labs read them at
  runtime and never hard-code them.
- Interactive budgets/sims are **models** (tagged THEORY/DERIVED); they are shown alongside
  the real measured anchors, never in place of them.
- No empirical finding is presented as a universal physical law; no novelty is claimed.
- The receiver's exact coordinates are deliberately omitted from the app.
- The wave simulator is a simplified scalar-wave teaching model, **not** a full
  electromagnetic simulation, and says so.

## Verified findings surfaced (all independently reproduced)

From `data/metrology.json` (fresh-perspective campaign):

- **Inter-channel noise coupling** |ρ| ≈ 0.18 / 0.14 → ~15–17 dB isolation (origin internal-vs-external *not* established; needs a terminated-input bench capture).
- **Fleet as a frequency reference** — ~1.2 ppm receiver-LO drift over 20 min, Allan σ∝τ (common-mode is not by itself proof without an independent reference).
- **~1 % coherence floor** (|γ|∞ ≈ 0.987), SNR-independent, with per-burst median 0.96.
- **Observability budget** — ~25,214 messages → ~137 cluster samples → ~13 effective looks on the weak axis (κ≈2.6); a synthetic multi-sector geometry restores the looks, so km-scale blind localization is a geometry / effective-sample-size limit, **not** a fundamental wall.

## Independent verification

Each of the four new labs built in this round was audited by a separate reviewer agent for
scientific honesty, static-safety (no engine dependence), runnability (`node --check`), and
genuinely-interactive controls. Verdicts: Observatory game PASS; RF Detective / Wave Physics /
Research Atlas PASS-with-fixes — all flagged fixes were applied (a hard-coded finding value
replaced with the data-sourced one, a mischaracterised localization figure corrected, a
synthetic value re-tagged, and the superseded `310 m` card reconciled to the corrected sub-km record).
