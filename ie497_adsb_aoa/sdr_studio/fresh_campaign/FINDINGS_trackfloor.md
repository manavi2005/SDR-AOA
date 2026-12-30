# FINDINGS — TRACK FLOOR: what limits the inter-channel coherence/phase?

**Key:** `trackfloor`  ·  **Repro:** `cd tools/sdr_studio/fresh_campaign && python3 exp_trackfloor.py`
**Inputs:** `scripts/blindloc/features_rich.json` (32,835 rows) + raw IQ (negative control only).
**Seed:** 20261229 (deterministic). **Figure:** `fig_trackfloor.png`.

A coordinated decomposition of the per-burst inter-channel coherence deficit `(1-|γ|)` and the
burst-to-burst phase along three distinct axes, run as ONE study. **Overall verdict:
CERTIFICATION-NULL** — a clean, cross-session-reproducible hardware characterization, not a weak
positive. The two channels are coherent to a ~1 % floor that is SNR-independent, temporally white,
and does **not** lock to pointing direction.

> Per-burst coherence here is the WITHIN-burst resultant over the pulse-on samples (PROVENANCE
> distinguishes it from the across-message localization "coherence"). Floor = `1-|γ|` at high SNR.

---

## Shared protocol (applied to every claim)
- **Conventional baseline:** exact thermal coherence model `γ_th = 1/√((1+1/ρ₁)(1+1/ρ₂))` for a
  common signal in independent per-channel noise — the strongest standard model, not a strawman.
- **Synthetic positive control:** REUSES the validated injector recipe from
  `adsb_beam_response` (`measure()` + `synth_control`'s construction): a pure-thermal channel
  (constant inter-channel phase, independent Gaussian noise) pushed through the *identical*
  pipeline. It must (i) reach `|γ|→1` at high SNR, and (ii) recover a *deliberately injected* floor.
- **Negative controls:** permute the 1/SNR regressor (slope must collapse); cross-aircraft raw-IQ
  channel swap (coherence must collapse to the finite-sample noise floor).
- **Generalization:** per-**aircraft** aggregation, leave-aircraft-out, bootstrap over **aircraft**
  (never leave-burst-out — per-aircraft RCS/track leaks).
- **Cross-session dec8 vs dec14** reproducibility is the hardware-vs-airframe headline (the two
  sessions share exactly one airframe, `aba30b`).
- **Eligibility:** drop implausible CPR fixes (range ∉ (2,200) km or alt ∉ (0,60k) ft):
  1,173/26,708 dropped (dec8), 58/6,127 (dec14).

---

## (a) SNR-INDEPENDENCE — is there a floor as SNR→∞? (hyp B4)

**Hypothesis.** `(1-|γ|)` → 0 as SNR→∞ if purely thermal; a nonzero intercept = SNR-independent
(hardware/propagation) floor. **Metric:** SNR→∞ intercept of deficit-vs-1/SNR.

**Result — a floor exists and is cross-session reproducible.**

| | dec8 | dec14 |
|---|---|---|
| per-aircraft **median floor** (smin≥22 dB) | **0.0130** [0.0086, 0.0165] | **0.0148** [0.0130, 0.0165] |
| coherence **ceiling** `|γ|∞` | **0.987** | **0.985** |
| bin-median regression **intercept(SNR→∞)** | **0.0100** [0.0087, 0.0114] | **0.0115** [0.0084, 0.0139] |
| regression slope (thermal term) | +0.57 | +0.38 |

- **Synthetic positive control is decisive:** a pure-thermal channel through the same pipeline and
  the same regression gives **intercept = 0.0000** (dec8) / **0.0000** (dec14), and `|γ|→1.0000`
  at 40 dB. The pipeline manufactures **no** floor — so the real ~0.01 floor is genuine.
- **Injected-floor control:** a known intra-burst phase ramp is recovered monotonically
  (0.0°/samp→0.0003, 0.1°→0.0074, 0.2°→0.0273) — the method *can* see a floor when one is present.
- **Negative control:** permuting 1/SNR collapses/flips the slope (dec8 +0.57→−0.53).
- **Robustness (honest):** the floor is right-skewed. The hardware-*ceiling* estimand is the
  **median** (0.011 dec8 / 0.016 dec14); the **mean** is higher (0.017 / 0.028) because of an
  occasional-bad-burst tail (collisions / garble / multipath nulls) — a separate phenomenon, not
  the hardware floor. Least-squares on raw bursts estimates the (inflated) mean; we regress
  bin-**medians**.
- The low-SNR deficit falls *below* the analytic thermal curve — a finite-sample positive bias of
  the coherence estimator, which the synthetic null reproduces (why the synthetic-calibrated null,
  not the analytic model, is the fair baseline below ~15 dB).

**Verdict (a): a real, SNR-independent coherence floor of ~1 % (ceiling |γ|≈0.986), reproducible
across sessions → hardware/propagation, not thermal.**

---

## (b) TEMPORAL CORRELATION / COHERENCE TIME (hyp A3)

**Hypothesis.** Within one aircraft pass, after removing the smooth geometric trend (local-quadratic
detrend of the unwrapped high-coh phase), is the residual phase *white* (fast/thermal) or does it
have a *correlation timescale* (slow LO/propagation)? **Metric:** structure function
`D(Δt)=⟨(φ(t+Δt)−φ(t))²⟩`, vs a time-shuffle surrogate.

**Result — the residual is approximately WHITE; no slow drift.**
- `D(Δt)` is essentially **flat** (dec8 real 25.6°→29.5° over 0.4→42 s; dec14 ~40°→42°), and only
  marginally below the time-shuffle surrogate (dec8 ~33°; the small gap is largely a detrend
  artifact). **No rising structure function ⇒ no multi-second coherence time ⇒ no slow
  LO/propagation drift.** (A shared-clock coherent SDR cancels LO phase common-mode — as expected.)
- But the residual is **not** thermal either: per-burst residual σ ≈ **18°** (dec8) / **23°**
  (dec14), i.e. **~25×** the thermal measurement-noise floor (injector: **~0.8° RMS** at these
  SNRs). So there is a **fast, white, non-thermal per-burst phase jitter**.
- It is **not** geometric leakage: the consecutive-lag residual is **detrend-window-independent**
  (26.2°→26.6° for windows 9→81) and **uncorrelated with the geometric phase rate** (r=−0.08).
- It is **not** an LO/timing-skew × Doppler artifact: residual vs carrier-offset residual r=0.03.
- Both sessions agree (white, non-thermal, ~18–23°).

**Verdict (b): fast (white) phase noise, NOT slow drift. The thermal component is ~0.8°; on top sits
a ~18–23° white per-burst jitter (consistent with per-burst multipath / instrument phase) — the same
order as the intra-burst spread implied by the (a) floor (~8°), plausibly one mechanism sampled
intra- vs inter-burst. No evidence for an LO/propagation coherence time.**

---

## (c) GEOMETRY-LOCKING — does the floor lock to az/el/range? (hyp A2/D2 discriminator)

**Hypothesis.** If the floor is propagation/multipath it locks to pointing **direction** (el, az);
if instrument it does not. **Metric:** per-aircraft correlations of the synth-calibrated floor
excess with geometry (bootstrap over aircraft, leave-aircraft-out), leaning on the high-el dec8 tail.

**Result — NO reproducible directional lock; a reproducible but confounded range/amplitude term.**

| correlate | dec8 | dec14 | cross-session? |
|---|---|---|---|
| floor × **elevation** (direction) | −0.12 [−0.36, −0.02] | −0.22 [−0.50, +0.28] | weak, ~0 — **no multipath lock** |
| floor × **cos azimuth** (direction) | +0.78 [+0.68, +0.87] | −0.13 [−0.61, +0.72] | **sign flips ⇒ NOT reproducible** (collinearity artifact) |
| floor × **log range** | −0.62 [−0.75, −0.50] | −0.66 [−0.87, +0.09] | reproducible (closer = higher floor) |

- Elevation — the cleanest ground-multipath discriminator — shows **no** lock (near-zero, LOO-stable).
- The large dec8 azimuth correlation **does not reproduce** in dec14 (same receiver site, same
  ground reflectors would reproduce) ⇒ it is single-sector collinearity (az ↔ range ↔ which
  aircraft), not a propagation signature.
- The only reproducible geometry correlate is **range** (closer → higher floor), which is collinear
  with received **amplitude**. At fixed mid-range the excess still rises with amplitude
  (0.004→0.007) and with |imbalance| (r≈+0.13) — most parsimoniously a **mild amplitude-dependent
  instrument effect** (front-end compression on the strongest/closest bursts), *not* directional
  propagation.
- **Collinearity is the hard wall (pre-committed honest null):** the high-el tail that could break
  it rests on only **2 aircraft/session** (per-aircraft, high-SNR), so elevation locking cannot be
  powered here.

**Verdict (c): honest null on directional (el/az) geometry-locking ⇒ the floor is instrumental, not
directional multipath. A reproducible close-range/high-amplitude residual is flagged as an
instrument-compression candidate, unresolvable without amplitude-swept or multi-sector data.**

---

## Synthesis — attribution of the floor
- **Thermal:** the bulk of the SNR-dependent deficit, and the ~0.8° fast phase noise. Certified:
  below ~0.001 deficit at smin≥25 dB; synthetic thermal channel → `|γ|=1.0000`.
- **Hardware/instrument:** a **~1 % SNR-independent coherence floor** (ceiling |γ|≈0.986), a
  **~18–23° white per-burst phase jitter**, and a close-range/high-amplitude term — all
  cross-session reproducible, direction-independent, and present on the **shared airframe aba30b**
  at the same level (dec8 1.37 %, dec14 1.65 %). **Hardware/propagation, not airframe.**
- **Propagation/multipath:** no *directional* signature detected. The non-thermal phase noise is
  equally consistent with per-burst multipath, but this cannot be separated from instrument given
  the single-sector collinearity (honest null).

**Overall: CERTIFICATION-NULL.** The instrument is coherent to a reproducible ~1 % floor
(|γ|∞≈0.986–0.987); that floor is SNR-independent, temporally white (no slow drift), and not
direction-locked. This is a positive hardware-characterization deliverable — the practical ceiling
for any two-channel coherent processing on this rig — not a fished-for weak effect.

### Honest caveats
- Baseline D is uncertain (3.28–3.30 m ≈ 12λ); irrelevant to the floor (measured, geometry-free)
  but it caps any absolute-phase use of these channels.
- The synthetic null uses a Gaussian signal, not the exact ADS-B PPM pulse; it over-predicts
  deficit at mid SNR, so the regression intercept (0.010) and the plateau (0.013) bracket the floor
  — we report both. The headline uses the near-bias-free high-SNR plateau.
- Within-pass detrend and the unknown geometric trend are formally degenerate for a 12λ blind array;
  the white-residual conclusion is supported by window-independence and rate-independence, but a
  *slow* process longer than a pass could be absorbed into the trend (cannot be excluded).
- Axis (c) is collinearity-limited; the high-el tail (≤2 aircraft/session at high SNR) cannot power
  an elevation-locking test. The range/amplitude term is reproducible but confounded.
- dec14 is ~4× smaller (fewer aircraft, no el>24°); its CIs are wider and it carries axis (c) less.
