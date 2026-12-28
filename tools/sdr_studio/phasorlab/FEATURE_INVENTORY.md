# PhasorLab 1090 — Feature Inventory (E01–E32 vs what already exists)

**Status:** Milestone-1 audit. The 32 "experiences" come from two source proposals (an architecture
proposal + a wrapper proposal), treated as *candidate specification*, not
verified requirement. This file maps each proposed experience onto the **existing** SDR Studio
code (`static/js/labs/*.js`, `scripts/*.py`, `static/data/*.json`) with an honest status.

**Dataset facts used here (real, from `metrology.json` / `CLAIM_REGISTRY.json`), not the proposed spec:**
eligible messages **25,214 is dec8 alone** (dec14 = 5,890); aircraft clusters **124 (dec8) / 61 (dec14)**,
NOT "312"; cluster ESS 137 and weak-axis looks ~13 are **dec8** derived heuristics; there is **no verified "32,835"**
(C01 UNVERIFIED). Baseline ~3.29 m ≈ 12 λ, length uncertain. Receiver coordinates stay out of all artifacts.

**Status vocabulary:** ALREADY (substantially exists) · PARTIAL (some exists) · VIA-ENGINE (reuse existing
engine/data + modest new UI) · NEW-ENGINE (genuinely new numerics) · NEEDS-DATA · NEEDS-HARDWARE · QUESTIONABLE
(scientifically dubious pending validation).

---

## The map (E01–E32)

| ID | Title | Existing component | Status | Notes |
|----|-------|--------------------|--------|-------|
| **E01** | Grating-Cone Cathedral (3D 24-cone slicer) | `explorer.js` (3D Chicago map, bearing cones, "12λ aliases" fan via `aliasSet()`), `array.js` (array-factor grating lobes), `scripts/adsb_dynamic_ambiguity.py` | PARTIAL | 3D map + yellow geometric bearing cones + a cyan alias fan exist. The azimuth alias **count is already dynamic per observation** (`aliasSet` solves the wrapped-phase integer branches for the real az/el). Missing: true 3D *cone* surfaces (current fan is a 2-D azimuth wedge), and a branch count derived **from phase alone** over the full direction domain. "24" is an upper bound near broadside, not a constant (C17). The full 3-D cone engine is the headline new build. |
| **E02** | 25,214→13 shrinkage compressor (ESS) | `infouniverse.js` | ALREADY | Exactly this: animated collapse N → cluster-ESS → weak-axis looks, ICC slider, 2×2 Fisher, real dec8 anchor (25,214 msgs → 137 cluster → ~13 weak looks). Already labels 124 aircraft / dec8-only correctly. |
| **E03** | Blind pin-drop observatory (receiver loc.) | `localization.js` (blind grid-search, Monte-Carlo, CRLB, landscape), `scripts/adsb_selfloc.py` + `blindloc/`, `discoveries.js` "baseline" | PARTIAL | Interactive **synthetic** blind fix (grid-search over a prior box, MC error histogram, Fisher) is complete. The **real-data** blind pin-drop (sub-km 0.74–0.91 km, North-biased; C14/C15) lives in scripts/docs, not yet wired as a baked interactive "observatory." |
| **E04** | 1% coherence ceiling & correlated-noise bench | `metrology.js` (coh + noise views), `detective.js` (combine/bench) | ALREADY | Coherence-deficit-vs-SNR with the measured ~1.3% floor and ceiling 0.987; 2-channel correlated-noise bench with combining-gain curve. Verified numbers (C04/C08). |
| **E05** | Dual sky dome (amp vs phase cross-session) | `static/data/calmap.json` (az/el phase grid), `scripts/adsb_gauge_crosssession.py`, `sim_dual_landscape.py` | PARTIAL | **Phase** sky-map + held-out cross-session phase transfer exist (calmap + gauge script). The **amplitude** dome is blocked: dec8 amplitude is absent from `features.json` (0/17319) and needs IQ re-extraction (deferred) — so the amplitude half is **NEEDS-DATA**. Honest numbers: aggregate amp r≈0.49, per-burst R²≈0.022 (C10/C11). |
| **E06** | Antenna VAB (counterfactual array) | `array.js` + `beamforming.js` + `planner.js` + `observatory_game.js` | ALREADY | Drag ENU elements, coherent groups, 3-D array factor, aperture/rank/grating/DOF (`array.js`); beam patterns, nulls, SINR, MVDR/ZF (`beamforming.js`); side-by-side geometry scoring on identical traffic (`planner.js`); credit-budget design game (`observatory_game.js`). Collectively this *is* a counterfactual proving ground. |
| **E07** | Confounder autopsy clinic (0.54→0.17 rate) | `detective.js` "commonmode" (leave-one-out control), `metrology.js` osc (changing-fleet / Doppler confounds), `scripts/adsb_dynamic_ambiguity.py` | PARTIAL | The confounder-control *pattern* exists (LOO, null controls, confound toggles). The specific phase-**rate** autopsy (raw 0.54 was a dt-confound → standardized ~0.17; C13) is a real result but lives in the script/`DYNAMIC_INFERENCE.md`, not an interactive clinic. Do not read 0.17 as "17% of the rate." |
| **E08** | 1.2 ppm LO-drift detective | `metrology.js` osc, `detective.js` "commonmode" | ALREADY | Fleet-as-frequency-reference, common-mode recovery, Allan σ∝τ overlay vs measured dec8, confound toggles. Attribution to the LO crystal is flagged HYPOTHESIS (C19) — the lab already says so. |
| **E09** | DPX phasor persistence & 2×2 covariance gyroscope | `metrology.js` noise (2×2 covariance, IQ scatter, cross-product cloud), `multipath.js` + `wavephysics.js` phasor canvases | PARTIAL | The 2×2 noise-covariance visualization and per-path/per-element phasor canvases exist. A **DPX-style persistence/phosphor** density display does not — that is the new piece. |
| **E10** | First-person rooftop/cockpit walker | `explorer.js` "Lab View" | PARTIAL | Rooftop first-person-from-receiver view exists: look az/el/FOV, AR skyline over a real lab-window photo (approximate pose, see `CALIBRATION.md`), radar pings at real reply times, recorded-IQ playback. The **cockpit / aircraft-POV** half is not built. |
| **E11** | Microsecond PPM pulse / 2.4 MSPS microscope | `waveform.js` | ALREADY | Synthesizes the 8 µs preamble + 112 PPM-bit Mode-S frame at 2.4–20 MHz, shows |IQ|, the preamble correlator, CRC, and the bit-error wall as you slide to 2.4 MSPS. The core sampling-limit lab. |
| **E12** | Mode-S top/bottom diversity & banking polarization | — (`multipath.js` has V/H Fresnel only) | NEEDS-DATA | We cannot tell top- vs bottom-antenna transmissions from the 2-ch capture, and bank-angle polarization change is not measured. `multipath.js` models reflector V/H polarization but not aircraft antenna diversity. Would be synthetic/illustrative at best; no data to ground it. |
| **E13** | 0.2° passband group-delay lab | `metrology.js` spec (passband ripple, IQ image rej.), `multipath.js` freqresp | QUESTIONABLE | Inter-channel **passband/phase-match certification** exists (ripple ≈1.2 dB RMS, IRR 54/59 dB — real). But using **group delay to size the baseline is a NEGATIVE result** (C12: single-burst R²≈0.012, bandwidth-limited at 2.4 MSPS, cannot separate 3.3 vs 3.9 m). Build only as a "why this fails" demo (→ Failure Atlas), not a working baseline tool. |
| **E14** | Hypothetical-outcome localization cloud (cluster bootstrap) | `localization.js` Monte-Carlo, `detective.js` "ess" (bootstrap CI, ellipse), `blindloc/` cluster-robust scripts | VIA-ENGINE | A thermal Monte-Carlo error cloud + bootstrap-CI machinery already exist. The addition is **cluster-level** (aircraft-resampling, not per-message) bootstrap rendered as animated hypothetical-outcome draws — modest new UI over existing engines. |
| **E15** | Lake-Michigan void & corridor sculptor (interactive Fisher eig) | `infouniverse.js` (2×2 Fisher + eig + uncertainty ellipse), `observability.js` (Jacobian SVD / gauge), `scripts/sim_second_baseline.py` | PARTIAL | Interactive Fisher eigen-axes + uncertainty ellipse already respond to sky-sector geometry (`infouniverse`), and the SVD/gauge view + real-geometry CRLB ellipse (the E-W ridge) exist. A dedicated **geographic** void/corridor sculptor is new UI over these engines. |
| **E16** | Synthetic hardware-fault escape room | `detective.js` | ALREADY | Six scored forensic scenarios (missing-3 dB, common-mode, ESS, grating, over-fit calibration, "real but from where"), each with provenance-tagged evidence and a graded verdict. This *is* the escape room. (Distinct from the C16 "4 m" meter-scale localization claim, which is synthetic-only — see below.) |
| **E17** | Packet-collision algebraic de-interleaver | `waveform.js` (collision synth + CRC), `beamforming.js` (ZF null), atlas/discoveries findings | PARTIAL | Collision synthesis (Δt / rel-power / CFO) + decode exists; 2-ch spatial separation exists. But real-frame de-interleaving is weak: complex-null +16 dB measured on favorable overlaps, yet 2-ch SIC gave **0 extra on real masked frames** and collision-recovery was partly retracted. Keep claims bounded. |
| **E18** | Binaural interferometric sonification | — (measured phase/coherence data exists) | NEW-ENGINE | No WebAudio/sonification anywhere. A new output modality over existing measured inter-channel phase/coherence. Novel but low scientific priority. |
| **E19** | Sky-crossover altimeter junctions | `explorer.js` conflicts (NM/ft thresholds, close-pair scoreboard, 3-D tracks), `discoveries.js` "levels" (quantized altitude floors) | VIA-ENGINE | 3-D track crossover + conflict detection and the invisible-altitude-floors finding both exist. A dedicated "altimeter junction" view is new UI combining the explorer track/altitude engine with the levels data. |
| **E20** | 8-bit ADC clipping & AM-PM bench | — (`waveform.js` has noise floor only) | NEW-ENGINE | No quantizer, clipping, or AM-PM model. Purely synthetic/illustrative; needs genuinely new DSP numerics. We have no measured AM-PM for our front end, so it stays a teaching bench, not a measurement. |
| **E21** | 112-pulse oscillator fingerprint gallery | `discoveries.js` "census"/"spoof"/"integrity" | PARTIAL | Per-emitter RF fingerprint census + von Mises GLRT anti-spoof (AUC ≈0.97) + fused integrity monitor already exist on real data. A per-aircraft "112-pulse oscillator signature gallery" is new presentation over the existing fingerprint features. |
| **E22** | Third-receiver clock-drift bridge | `discoveries`/atlas "RX3 coherent lock" (NEGATIVE), preset `adsb_pair_rx3` | QUESTIONABLE | **Software sync of a free-running 3rd dongle was a NULL result** — LO phase noise washes out across-burst coherence (atlas negative finding). Only a clearly-labeled synthetic demo is honest; a real coherent RX3 is **NEEDS-HARDWARE** (disciplined/shared-clock 3rd channel). Do not portray as solved. |
| **E23** | Wrapped-Kalman vs greedy-unwrap tracker | `scripts/adsb_dynamic_ambiguity.py`, `DYNAMIC_INFERENCE.md` | VIA-ENGINE | A wrapped maximum-likelihood smooth-phase tracker vs naive greedy unwrap (which cycle-slips) already exists as a script on real measured phase. Surfacing it interactively is new UI over an existing estimator + data. Honest result: bearing-**rate** partially recoverable, **absolute cone NOT resolved** (C13); the proposal's 98% absolute ID is simulation-only. |
| **E24** | Wegert complex-visibility domain-coloring canvas | — (γ / cross-spectrum data exists in `metrology.js` coherence, `discoveries.js`) | VIA-ENGINE | The complex-visibility data (coherence γ, cross-spectrum) exists; a Wegert phase-portrait/domain-coloring renderer is a new drawing widget over it. Nice visualization, low scientific priority. |
| **E25** | ISA cold-air altitude refractometer | `discoveries.js` "horizon" (geometric k=1 vs refracted k=4/3) | VIA-ENGINE | The geometric-vs-refracted radio horizon already appears on real detections. An interactive ISA/refractivity "refractometer" (tune temperature/N, watch the horizon and altitude error move) is new UI over that data. Keep it theory/illustrative — we have not independently measured refractivity. |
| **E26** | Rooftop Fresnel / SNR multipath mapper | `multipath.js` (image-source + Fresnel materials incl. Lake-Michigan water, real Chicago OSM buildings, phase bias, freq/impulse response), `explorer.js` Lab View | PARTIAL | A near-complete Fresnel multipath engine over **real** rooftop geometry already exists. Missing only an explicit SNR-vs-geometry heatmap. Caveat: the "multi-scatterer >260 m bias" was **refuted** on real data (single reflector caps ≈90 m) — don't resurrect it. |
| **E27** | Ghost-plane / geometric non-identifiability theater | `localization.js` (ridged objective, "precise but wrong"), `discoveries.js` "baseline2" (single-vs-dual ridge collapse), `observability.js` (gauge directions), `sim_dual_landscape.py` | PARTIAL | The non-identifiability content is substantially present: wrapped-phase cost ridges, the gauge that mixes baseline length with directional phase, and the single→dual-baseline ridge collapse on real data. A theatrical "ghost-plane" presentation is new framing over existing engines. |
| **E28** | Rotating-boom / sliding-rail synthetic aperture | — (`adsb_radar_rotation.py` is a *different* phenomenon) | NEEDS-HARDWARE | We never moved our antenna — the fixed 2-ch array has no synthetic-aperture captures. `radar_rotation.json` recovers an **external** rotating SSR's period (≈13 RPM), not our aperture. A real rotating-boom/sliding-rail needs motorized hardware; a synthetic twin is possible but must be labeled counterfactual. |
| **E29** | SAR vs Van Cittert–Zernike mythbuster | — (coherence/visibility concepts exist) | NEW-ENGINE | No SAR or VCZ engine. A synthetic/illustrative teaching module contrasting coherent moving-aperture synthesis vs incoherent-source coherence. Conceptual; not tied to our data; low priority. |
| **E30** | Multi-band (FM + ADS-B) vernier sandbox | — (ADS-B caches only; FM lives in sibling `ie497_hls_sdr_aoa/`) | NEEDS-DATA | No FM captures are wired into `sdr_studio`. Needs the FM/HLS data imported, and must **not** imply cross-frequency ambiguity resolution is automatic (INTEGRATION §5). |
| **E31** | Pre-registered hypothesis ledger | `atlas.js` (timeline + findings, negatives/corrections first-class), `phasorlab/CLAIM_REGISTRY.json` | PARTIAL | An honest, status-tagged research-arc ledger exists (verified/negative/correction counts). But it is **retrospective**, not a true pre-registration workflow (lock predictions → score against a holdout). The "strictly-proper, cheat-proof SHA-256 holdout" version was **RETRACTED** as overclaimed (C21). This is also the Failure-Atlas seed. |
| **E32** | Citizen-RF calibration challenge | `detective.js` (scored challenges), `observatory_game.js` | PARTIAL | A local, single-user scored-challenge engine exists. A networked "citizen science" challenge (accounts, shared holdout, leaderboards) is out of scope (INTEGRATION §3: local JSON only), and the proper-scoring/holdout claims it would rest on were retracted (C21). |

---

## (a) Already covered — 19 of 32 (ALREADY or PARTIAL)

**ALREADY (6):** E02 (`infouniverse`), E04 (`metrology`), E06 (`array`+`beamforming`+`planner`+`observatory_game`),
E08 (`metrology` osc), E11 (`waveform`), E16 (`detective`).

**PARTIAL (13):** E01, E03, E05, E07, E09, E10, E15, E17, E21, E26, E27, E31, E32.

Most of the proposed statistics, metrology, waveform, beamforming and security experiences already exist as
working labs — the shared engines in `metrology.js`, `infouniverse.js`, `localization.js`, `observability.js`,
`array.js`, `beamforming.js`, `multipath.js`, `waveform.js`, `discoveries.js`, `detective.js`, `atlas.js` and
`explorer.js` cover far more of the spec than the 32-experience framing implies. The gap is usually a specific
view/UI, not the underlying numerics or data.

## (b) Genuinely new / worth building

1. **Dynamic ambiguity-cone engine (E01 headline).** Compute the admissible integer phase branches **per
   observation** from measured phase, baseline, λ and the direction domain, rendered as real 3-D cones — replacing
   any hardcoded "24" (C17). The azimuth count is already dynamic in `explorer.js`; the 3-D cone geometry and a
   phase-only (no ground-truth) branch solver are the new parts. (→ `phasorlab/ambiguity.js`.)
2. **Failure Atlas (extends E31).** An interactive gallery of our **real negatives**: unresolved absolute cone (E23/C13),
   cross-session phase instability (E05), group-delay baseline null (E13/C12), localization North-bias & the retracted
   310 m (C15), RX3 fusion failure (E22), retracted collision-recovery (E17), retracted cheat-proof scoring (C21).
   `atlas.js` tags negatives first-class already; this makes the mechanisms explorable.
3. **Measurement-to-Physics trace (cross-cutting).** Click any on-screen number → raw measurement → processing →
   observable → estimator → uncertainty → viz, each step tagged. New plumbing, high teaching value.
4. **Claim-registry provenance wiring (cross-cutting).** Bind on-screen numbers to `CLAIM_REGISTRY.json` status so
   nothing reads as more certain than it is. Cheap, high integrity payoff.

Lower-priority genuinely-new VIA/NEW-ENGINE items (nice, not essential): E14 cluster-bootstrap HOP cloud, E23
wrapped-vs-greedy tracker UI, E19 altimeter-junction view, E25 ISA refractometer, E24 Wegert canvas, E18 sonification,
E20 ADC/AM-PM bench (synthetic), E29 SAR-vs-VCZ (conceptual).

## (c) Do NOT build without more data / hardware (or at all as specified)

- **E22 Third-receiver bridge** — QUESTIONABLE + NEEDS-HARDWARE. **RX3 software sync did NOT work** (LO phase noise;
  atlas negative). Real version needs a disciplined/shared-clock 3rd channel. Synthetic demo only, clearly labeled.
- **E28 Rotating-boom / sliding-rail SAR** — NEEDS-HARDWARE. We never moved the antenna; `radar_rotation.json` is the
  *external* SSR's rotation, not our aperture. Only a labeled synthetic twin is honest.
- **E30 Multi-band FM+ADS-B** — NEEDS-DATA. FM captures aren't in `sdr_studio`; and don't imply automatic
  cross-frequency ambiguity resolution.
- **E12 Top/bottom diversity & banking polarization** — NEEDS-DATA. We can't label top vs bottom antenna or measure
  bank-angle polarization from the 2-ch capture.
- **E05 amplitude cross-session dome** — NEEDS-DATA (phase half is fine). dec8 amplitude is absent from the cache
  (0/17319); needs IQ re-extraction before the amplitude dome is real.
- **E13 Group-delay baseline lab** — QUESTIONABLE. Group-delay → baseline is a tested **null** (C12, bandwidth-limited
  at 2.4 MSPS). Passband certification is fine; a working baseline tool is not. Route to the Failure Atlas.
- **C16 "4 m" / meter-scale field localization** (implied by several) — SYNTHETIC-ONLY. ~4 m is the digital twin at low
  synthetic noise (~51 m at the real ~90° phase noise); real blind is sub-km (0.74–0.91 km). Conditional CRLB ≠ field accuracy.
- **Fabricated figures to exclude everywhere:** 32,835 (C01), 312 aircraft (C03), ICC 0.955 (C06), 25,214-as-combined-total
  (C02), and the 60 FPS / 1403 FPS perf numbers (C20).
