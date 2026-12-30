# Dynamic spatial inference — audit + first real result

*Response to the "Dynamic Spatial Inference / Multi-Observable Interferometry" campaign.
Scope here: Phase-0 audit of the flagged claims + the #1 experiment (dynamic ambiguity
resolution) on REAL held-out data. Not a blind implementation of all 7 phases — per the
campaign's own guidance, correctness over number of experiments. Local/uncommitted.*

## Phase-0 audit of the flagged claims (from our evidence + first principles)
| Claim (proposed) | Status on OUR data |
|---|---|
| 4.02 m receiver-localization RMSE | **Simulation only.** Real recordings ~310 m systematic error. |
| 98 % integer-cone identification | **Falsified on real data** (see experiment below). Prior amplitude approach: 24→17. |
| Amplitude cross-session corr ≥ 0.85 | Our measured ~0.75; **held-out cross-fit ~0.45**. Overstated. |
| Group delay distinguishes baseline at 6σ | **Unverified** — prior group-delay estimator lacked precision; systematic delay not ruled out. |
| 3rd-RX sync < 6 ns | **Not demonstrated** — our RX3-lock attempt was a null. |
| Vertical phase-centre explains the bias | Plausible mechanism, **not an established diagnosis**. |
| 4 novel publishable contributions | **Unverified** novelty + performance. |

**Math issues — all confirmed:** (1) a 2-element array forms exactly **one** spatial null
(subject to steering separability) — the hardware comparison overstated it; (2) a perpendicular
3rd antenna does **not** eliminate every integer ambiguity when both baselines are electrically
long; (3) a sharper MUSIC/MVDR peak does **not** imply better physical angular accuracy;
(4) group delay and carrier phase come from the **same IQ** → statistically dependent, cannot be
fused as independent likelihoods; (5) full-rank Fisher information = **local** identifiability,
not global uniqueness.

## Experiment: dynamic ambiguity resolution on real data (`scripts/adsb_dynamic_ambiguity.py`)
**Question:** does tracking the measured inter-channel phase over an aircraft's trajectory
collapse the per-message 12λ ambiguity (≈47 candidate cones) and identify the absolute cone —
*without* using the ADS-B position?

**Setup (honest, held-out):** real per-message measured phase (dec8, 60 aircraft ≥30 msgs);
ADS-B az/el used **only** as ground truth for scoring. Feasibility: the *true* phase is smooth
(median increment **1°/msg**, 0 % exceed the 180° unwrap limit) — the proposal's premise holds
noise-free — but the **real measured-phase noise is ~95° RMS**. Estimator: a wrapped
maximum-likelihood smooth-phase tracker (coherent-sum fit over bearing-rate + curvature), which
beats naive greedy unwrap (that cycle-slips at this noise).

**Result (corrected after an independent re-assessment with proper metrics):**
- **The earlier "rate-r ≈ 0.54" was a time-gap confound, NOT rate recovery.** It was the
  correlation of per-message phase *increments* diff(Φ); both true and recovered increments scale
  with the (highly variable, up to 26 s) message gap dt, so a **phase-blind constant-rate predictor
  scores ≈0.52** on that same statistic. On the correct deg/s rate metric that information-free
  predictor scores 0.00.
- **Proper rate metrics (independent re-implementation, 92 aircraft):** rate-correlation
  **0.17, 95 % CI [0.12, 0.24]** (above the ~0 null, so a *weak real* signal); regression slope
  α ≈ **0.04–0.38** (magnitude strongly compressed); **normalized rate-RMSE ≈ 1.0** (no better than
  predicting the mean rate); only **5 % of aircraft reach r>0.5**. Nulls ≈0 (shuffle +0.03,
  cross-aircraft −0.00).
- **Absolute cone is NOT resolved:** absolute-phase track-RMS ≈ **250–318°** ≈ the shuffle null.
  The **12λ wall for absolute bearing** persists.

**Verdict:** *Weak-but-real, heavily overstated earlier.* A wrapped-ML tracker recovers at most a
**weak, heavily attenuated version of the bearing-rate's temporal shape** (rate-r ≈0.17, slope ≪1)
for a minority of high-dynamic aircraft — it does **not** recover rate magnitude or absolute bearing,
and the headline 0.54 was a dt-confounded increment correlation, not rate recovery.
*Falsified on real data* — the proposal's 98 % **absolute** cone identification is a simulation result
(requires ≲40° phase noise); our 95° noise makes absolute identification unachievable from phase alone.

## Ranked findings
- **Confirmed:** per-message phase noise ~95° RMS; true phase smooth; wrapped-ML tracker recovers a
  **weak** bearing-rate *shape* (rate-r ≈0.17 [0.12,0.24], slope ≪1, nulls ≈0) — NOT the earlier 0.54.
- **Falsified (on real data):** 98 % absolute cone ID; 4 m localization; "rate-r 0.54"; amplitude corr ≥0.85.
- **Plausible / untested here:** vertical phase-centre bias; pulse-gated covariance; cross-session
  gauge absorption (Phase 2); group-delay precision with a better estimator.
- **Inappropriate:** SAR-like coherent virtual aperture under the burst-coherence model.

## Phase 2 — cross-session gauge analysis (`scripts/adsb_gauge_crosssession.py`)
**Question:** is the Dec-8↔Dec-14 phase-residual decorrelation caused by independently-fitted
calibration, or by genuinely changing physical phase? **Honest metric = held-out transfer**: train a
directional phase-residual map on one session, apply to the other, measure residual reduction.

**Gauge fit.** ψ is **near-non-identifiable** — the objective is nearly flat (dec8's wrapped-RMS
spans only ~93→104° across *all* ψ, a ~10° basin), because at 12λ the model term wraps ~12× and
explains almost nothing: the residual (~86–92°) sits just under the **uniform-circle bound of
103.9°**. Fitted ψ is therefore unstable to the grid/subset — on a fine grid dec8≈153°, dec14≈165°
(|Δψ|≈**12.5°**, offsets differ ~36°); *(an earlier coarse 2° grid of mine reported a spuriously
larger ~57° split — corrected here after the independent re-fit.)* Crucially, residual is nearly
identical under each session's own gauge vs the joint gauge (dec8 92→93°, dec14 86→88°) → the gauge
fit does **not** absorb reproducible phase structure.

**Config comparison (held-out dec8→dec14, residual-RMS raw→corrected):**
| Config | Δ improve | cell-corr |
|---|---|---|
| Independent per-session gauges | **−0.1°** | +0.05 |
| Common ψ + session-specific offset | **+1.7°** | +0.06 |
| Joint directional manifold (common gauge) | **−5.2°** (overfits) | +0.23 |

(*Common surveyed baseline*: not available — we have a surveyed receiver position but **no surveyed
baseline azimuth**, so ψ must still be fitted. *Session-specific hardware delay*: at a single carrier
the delay is degenerate with a constant phase offset, i.e. identical to the common-ψ+offset row.)

**Controls validate the method.** Injecting a **reproducible** directional field on both sessions →
held-out Δ **+21.8°**, cell-corr **0.99** (the method transfers real structure); **independent**
fields per session → Δ −14.3°, corr 0.04. So the real-data failure is *not* a power/sensitivity
limitation — when reproducible structure exists, this exact pipeline finds it on these same aircraft.

**Aircraft-level bootstrap** (real, joint manifold, 300×): held-out improvement **−5.1°, 95% CI
[−11.0, +0.5]°** → includes 0 only at its top edge: **no significant cross-session phase transfer.**
A **label-shuffle null** (randomised cell-map) gives Δ≈−15.5°; the real −6° is only *slightly* less
harmful than a random map — i.e. a faint trace of shared physics-core structure, nowhere near
predictive. (The real per-cell map correlation 0.25 vs 0.99 positive / 0.07 negative reflects that
residual shared structure, not a learnable per-session calibration.)

**Elevation-phase / northward-bias diagnostic:** residual-vs-elevation slope is **not reproducible**
across sessions (dec8 +0.76°/°el, dec14 +0.19°/°el). No consistent elevation-dependent phase term,
so an el-phase term does **not** cleanly explain the northward localization bias (and would not be
separable from receiver-position info anyway without surveyed truth).

**Verdict (carefully scoped):** **the tested common-gauge calibration models do NOT restore
meaningful cross-session phase predictability** — a verified negative result, reported as such (not
tuned away). What this does **NOT** establish (earlier drafts overclaimed this — corrected):
- it does **not** prove the residual is *irreducible* (untested calibration models may still exist);
- it does **not** establish *changing multipath* (or any specific physical mechanism) as the cause;
- the **positive control** establishes sensitivity to the **particular injected field**, not
  universal statistical power to detect any reproducible structure.
Open questions deserving further work: the **near-uniform circular residual distribution** (sits
just under the 103.9° random bound) and the **weak baseline-azimuth identifiability** (flat ψ
objective) — these, not a proven physical mechanism, are what the data currently supports.
**Independently verified**: a from-scratch re-implementation reproduced every headline — negative
held-out Δ under both gauges (−9°/−6°), positive control +26.6° (corr 0.99), negative control −19°,
bootstrap CI [−12.5°, +0.04°] — and corrected my ψ-split number (12.5°, not 57°); the
cell-correlation is the weakest metric (we rely on held-out Δ + bootstrap + shuffle null, which agree).

**Honest limitations:** (i) cross-session **amplitude** correlation (the other half of the observed
discrepancy) could **not** be recomputed — dec8 amplitude is absent from `features.json` (0/17319);
verifying "amplitude reproducible under the common gauge" needs per-channel amplitude re-extracted
from the raw IQ (deferred). (ii) Full **per-config blind localization bias** is the Phase-3
localization machinery (not re-run here); surveyed coordinates were kept out of all estimators.
(iii) Independent verification: **done — supports the negative result** (see Verdict).

## Task A — amplitude reproducibility (re-extracted dec8 from IQ)
dec8 amplitude was missing from the cache, so it was **re-extracted from the raw IQ** (2434 dec8 +
2261 dec14 bursts, identical noise-corrected per-channel power definition, coh≥0.5, clipping <2%).
Metric: the **inter-channel imbalance** `10log10(P2/P1)` vs direction — this cancels per-aircraft RCS
(ratio of the same aircraft's two co-located channels), leaving the antenna/hardware directional
ratio, which *should* reproduce across dates.

**Result — amplitude pattern reproduces (modestly), independently verified.** My first pass gave
r≈0.67 on a subsampled ~3 k-burst set (27 cells); an **independent re-extraction using all 20,577
matched bursts corrected this to a central r ≈ 0.49** (0.44–0.52 by aggregation; 0.60–0.63 only at the
stricter ≥15–20 bursts/cell cutoffs — so 0.67 is the high end, not the central value). It is a real
positive: bootstrap 95% CI **[0.30, 0.74]** excludes 0, permutation null ≈ 0 (**p = 0.0004**),
jackknife-stable, and robust to SNR/range (partial r ≈ 0.38 controlling both). Decisive control: the
two sessions share only **1 common airframe** (117 vs 58 ICAOs) yet the correlation holds → it is a
**receiver/antenna directional property**, not airframe idiosyncrasy (imbalance is a within-burst
channel ratio, so RCS/range/Tx-power cancel).

**Two honest caveats (from the verifier):** (1) the "session offset" is **direction-dependent ~1 dB**,
not a clean global constant (global medians differ only ~0.1 dB). (2) **Held-out per-burst prediction
FAILS** — a dec8-trained cell map predicts individual dec14 bursts at RMS 4.8 dB, *worse* than dec14's
own mean (3.4 dB); the ~2.6 dB per-burst scatter swamps the ~1–2 dB directional signal. So amplitude
reproducibility is a **real but modest aggregate (cell-median) effect with no useful out-of-session
predictive power at the individual-burst level.**

**Amplitude-vs-phase reproducibility difference, quantified (item 8).** Paired bootstrap over the 61
(az,el) cells common to both sessions (amplitude re-extracted from IQ; phase = circular-mean dphi):
amplitude **r = +0.42**, phase **r = +0.11**, **difference +0.32, 95 % CI [−0.09, +0.75]** (positive in
**94 %** of bootstraps). So amplitude *is* more reproducible than phase — but the difference is
**suggestive, not conclusive** (the CI grazes zero). This is the honest "amplitude a bit more stable
than phase" statement with its uncertainty attached.

**The observed discrepancy, scoped honestly:** the inter-channel **amplitude** directional pattern
reproduces across sessions at the aggregate level (r≈0.49, CI excludes 0, null 0), **more than** the
**phase** residual pattern (r≈0.25, no held-out transfer). The difference is real but modest — amplitude
carries a weak-but-reproducible directional antenna-ratio; phase does not reproduce. Neither result
identifies the physical cause of the phase non-reproducibility (see the scoped Phase-2 verdict).

## Task B — Phase 3 blind receiver self-localization (independently reimplemented & verified)

**First, the caveats, because they bound everything below.** The phase objective is **severely
ill-conditioned**: 12λ wrap ambiguity, weighted residuals ~75–96° (near the uniform-circle random
bound), best coherence only 0.22–0.46, and single-sector WSW traffic → an E–W GDOP ridge. Consequence:
**every point estimate is an unstable draw** — the no-nuisance error ranges **0.2–6.5 km** from aircraft
sampling/seed alone. So the previously cited **~310–323 m is NOT a stable, reproducible figure**; it is
one favourable draw from a wide distribution (balanced sampling can reach sub-600 m *or* give ~5–6 km).

**Headline (independently verified, genuinely blind).** A multi-scale **±60 km search centred on the
aircraft centroid (35–54 km from the true receiver, NOT truth-centred)**, with a held-out semiparametric
directional nuisance g(az,el), localizes the receiver to **sub-km**:
- **dec8:** no-nuisance median **3.76 km** → semiparametric median **0.74 km** (6/6 splits improved,
  0.34–1.13 km), landing on truth (e.g. @41.880,−87.646 vs surveyed 41.883,−87.647).
- **dec14:** no-nuisance median **6.52 km** → semiparametric median **0.91 km** (5/6 splits 0.39–1.17 km;
  **one catastrophic split at 4.96 km**).
- **11/12 blind splits land sub-1.2 km** → the gain is **real, not an artifact of truth-centred bounds**
  (this was the decisive check). Surveyed receiver used for scoring only; all az/el recomputed from the
  candidate receiver.

**Three honest, verified caveats on that headline:**
1. **The dominant lever is balanced per-aircraft weighting, not the nuisance.** A plain balanced
   parametric fit with **no nuisance** already reaches **0.4–1.3 km** (dec8 median 0.81–0.93, dec14
   0.39–1.27 over caps 40/50/80). The nuisance mainly *rescues* splits where the flat objective jumped
   to a far secondary maximum; so part of the large "5.7→0.9 km" gain is against a data-starved baseline.
2. **The nuisance absorbs in-sample, sharpens only held-out.** On training data it roughly doubles
   coherence at *any* R (including wrong ones) — a strong absorber. It sharpens the fix (truth-vs-wrong
   contrast 1.23→1.5) **only when scored on held-out aircraft**. The train/test aircraft split is what
   preserves identifiability (this is items 5 & 7: learned on a subset, generalizes to held-out
   aircraft in-session). Transfer diagnostic: ~1/3–2/3 of the in-sample residual reduction transfers;
   the rest is per-aircraft overfit.
3. **Not uniformly robust** — the one 4.96 km blind split shows the ill-conditioning still produces
   occasional catastrophic errors.

**the proposal's 4.02 m: simulation-only.** Synthetic at the real ~90° phase noise already floors at ~0.3 km;
real blind is ~0.8–0.9 km median. The honest achievable blind number is **sub-km (~0.8–0.9 km median),
capped at ~km (not metres) by the 12λ + GDOP ill-conditioning** — the method is **not** wholesale
"falsified": its components (**range-homotopy** = the ±60 km multi-scale search; **projective
sky-crossover** = the coherence-consistency surface) were implemented, run, and *do* localize sub-km;
the *meter-scale* claim is what fails on real data.

**Reconciliation with Phase 2:** directional phase is reproducible **across aircraft within a session**
(so the held-out semiparametric works) but **not across sessions** (so cross-session calibration failed).

*Verification:* independent from-scratch reimplementation (geodesy, coherence-weighted wrapped-resultant
objective, nuisance) confirmed claims 2/3a/4 and ran the decisive blind test 3b on a cache regenerated
from the raw IQ (dec8 26.7k / dec14 6.1k messages, correct feet→metres geometry — a prior cache had a
~3× inflated elevation from an altitude-unit bug, which did not affect these recompute-from-candidate
results). *Still not run:* explicit vertical-phase-centre term and full profiled-Fisher coverage tables.

## Task C — differential group-delay audit (independent agent) — NEGATIVE
Tested the proposal's claim that the cross-spectral differential group delay τ resolves the baseline "at
6σ". It does **not** on this hardware — it reproduces, not beats, our prior unsuccessful timing.
- Physics: D=3.30 m → max inter-channel delay **11 ns** = only **0.17 rad (9.5°) of phase tilt across
  the band** — a tiny lever. Usable RMS bandwidth is only ~0.25–0.47 MHz (ADS-B PPM energy piles at
  baseband), not 1.2 MHz.
- Thermal CRLB ≈ **7 ns/burst** (would need SNR≥~23 dB or ~15 clean bursts/aircraft for 6σ; real SNR
  13.7 dB).
- Measured per-burst scatter **76–470 ns** (robust/std), with ~20 % threshold-breakdown railing — a
  synthetic positive control at the real SNR is ~48× worse than CRLB, confirming we're below the
  delay-estimation threshold, so the smooth CRLB doesn't even apply.
- **Decisive test:** correlation of measured τ with the geometric 11 ns swing τ_geo is **r = 0.014,
  bootstrap CI [−0.11, +0.14]** (includes 0); best |r| over *all* baseline azimuths is 0.053 (below
  the permutation null). **Trap flagged:** an OLS slope ≈ 1.03 (swing 22.6 ns ≈ expected) looks like
  success but its CI is [−7.7, +10.8] — a fit through noise, not recovery.
- Fixed hardware delay ≈ −3 ns (<1 sample, carries no baseline info). **Verdict: dead end for
  baseline/AoA recovery here** — "averaging down thermal noise" conflated with "resolving an 11 ns
  systematic." Script `scratchpad/group_delay_audit.py`.

## Next (if pursued) — highest value, not yet done
1. Cross-session gauge analysis (Phase 2): does the global baseline fit absorb the Dec-8↔Dec-14
   phase-residual decorrelation? (explains the amplitude-stable / phase-unstable discrepancy).
2. Fuse the recovered bearing-rate with amplitude + barometric altitude to test whether the
   *absolute* cone shifts above chance on held-out aircraft (expected: modest, honest).
3. Independent re-implementation of the tracker (Phase-7 verification) before any paper claim.
