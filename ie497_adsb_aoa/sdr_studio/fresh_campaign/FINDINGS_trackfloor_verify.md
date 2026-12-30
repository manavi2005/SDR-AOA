# FINDINGS — INDEPENDENT VERIFICATION of TRACK FLOOR

**Key:** `trackfloor_verify` · **Repro:** `cd tools/sdr_studio/fresh_campaign && python3 exp_trackfloor_verify.py`
**Inputs:** `scripts/blindloc/features_rich.json` (32,835 rows) + raw IQ (dec8/dec14 rx1/rx2).
**Seed:** 7788 (deterministic, *different* seed from the original's 20261229). **Figure:** `fig_trackfloor_verify.png`.

Independent re-implementation of the three-axis coherence-floor study. I wrote my own eligibility
filter, my own from-scratch coherence/phase estimator (from the PROVENANCE spec, **not** copied from
`measure()`), my own per-aircraft bootstrap, my own regression, and my own axis-B/axis-C code. I read
the prior `exp_trackfloor.py` only to match the estimands. I added two adversarial probes the original
did not run: a **finite-N estimator-bias test** and a **raw-IQ cache fidelity check**.

## Verdict: **CONFIRMED.** The headline numbers reproduce essentially exactly, and the two decisive
controls (synthetic-positive, cross-aircraft swap) hold. My new probes *strengthen* the claim: the
floor is not estimator bias. Two honest qualifications below (one fragile auxiliary control; dec14's
top SNR bin is not flat) refine but do not overturn the core claim.

---

## Axis (a) — SNR-independent ~1% floor — CONFIRMED (exact)

| quantity | prior | my independent run | match |
|---|---|---|---|
| floor dec8 (per-ac median, smin≥22) | 0.0130 [0.0086,0.0165] | **0.0130 [0.0086,0.0165]** | exact |
| floor dec14 | 0.0148 [0.0130,0.0165] | **0.0148 [0.0130,0.0165]** | exact |
| ceiling \|γ\|∞ dec8 / dec14 | 0.987 / 0.985 | **0.9870 / 0.9852** | exact |
| reg intercept dec8 | 0.0100 [0.0087,0.0114] | **0.0100 [0.0087,0.0114]** | exact |
| reg intercept dec14 | 0.0115 [0.0084,0.0139] | **0.0115 [0.0087,0.0141]** | match (seed) |
| shared airframe aba30b dec8 / dec14 | 1.37% / 1.65% | **1.37% / 1.65%** | exact |
| eligibility dropped dec8 / dec14 | 1173 / 58 | **1173 / 58** | exact |

- **Synthetic positive control (reused injector recipe):** pure-thermal through the pipeline →
  deficit 0.00030 @30 dB, 0.00003 @40 dB; the same bin-median regression on a synthetic set drawn at
  the real SNR distribution → **intercept 0.0001 (dec8) / −0.0000 (dec14)**. The pipeline manufactures
  **no** floor → the real ~0.01 floor is genuine. Injected intra-burst ramp recovered monotonically
  (0.0°→0.0003, 0.1°→0.0073, 0.2°→0.0283). All match the prior.
- **NEW — finite-N estimator-bias test:** a finite-sample coherence bias would scale ≈1/N, so halving
  the pulse-sample count should ≈double the noise-driven deficit. Recomputing coherence on **even-index
  pulse samples (½ N)** vs full N on high-SNR real bursts: deficit ratio **1.00 (dec8) / 0.97 (dec14)**
  — N-insensitive. **The floor is NOT an estimator artifact; it is a genuine within-pulse coherence
  loss** (channel filter/timing mismatch and/or per-burst phase structure). This is independent
  corroboration the original did not provide.
- **NEW — cache fidelity:** my from-scratch estimator reproduces the cached `coh` to
  **median \|Δ\| = 0.00000** (n=250/session). The cache is faithful; the floor is not a caching bug.

## Axis (b) — temporal whiteness — CONFIRMED

- Structure function `D(Δt)` is **flat**: dec8 25.6°→29.5° (prior 25.6°→29.5°, exact), dec14
  40.5°→42.0° (prior ~40°→42°), both only marginally below the time-shuffle surrogate (dec8 ~32–34°).
  No rising structure function ⇒ **no multi-second coherence time / no slow LO or propagation drift.**
- Residual is non-thermal: implied per-burst σ = `D/√2` ≈ **19° (dec8) / 29° (dec14)** vs thermal
  injector floor **0.7°** (≈25×). (The script also prints a raw unwrapped-residual std of 26°/32°,
  which is inflated by wrap outliers; the wrapped structure-function value is the apples-to-apples one
  and it matches the prior's 18°/23°.) Window-independent (26.2°→26.6° for w 9→81). CONFIRMED.

## Axis (c) — geometry-locking — CONFIRMED (honest null)

| correlate | dec8 | dec14 | reproducible? |
|---|---|---|---|
| floor × elevation | −0.127 [−0.366,−0.018] | −0.219 [−0.502,+0.294] | ~0, LOO-stable → **no multipath lock** |
| floor × cos azimuth | **+0.777** | **−0.137** | **sign flips → collinearity artifact** |
| floor × log range | −0.623 | −0.662 | reproducibly negative, confounded w/ amplitude |

All within rounding of the prior (−0.12/−0.22; +0.78/−0.13; −0.62/−0.66). High-el tail = **2
aircraft/session** → elevation-locking is underpowered, an honest null, not proof. CONFIRMED.

---

## Adversarial findings (refine, do not overturn)

1. **The "permute 1/SNR" negative control is fragile and non-load-bearing.** In my run the real slope
   does *not* cleanly collapse/flip: dec8 0.565→0.407 (no flip; the prior's "+0.57→−0.53" was one
   noisy draw), dec14 0.380→**1.280** (it *increased*). The permutation is numerically degenerate
   because the regression still bins by `smin`, so permuting the regressor just flattens the per-bin
   median → an ill-conditioned slope. This control should be dropped or redesigned. **The floor claim
   does not rest on it** — the load-bearing controls are the synthetic-thermal intercept→0 and the
   cross-aircraft raw-IQ swap, both of which hold decisively.
2. **Cross-aircraft swap nulls hard (decisive):** matched \|γ\| 0.989→swapped 0.082 (dec8),
   0.984→0.099 (dec14). The high coherence is genuine common signal, not a pipeline artifact.
3. **"SNR-independent" is slightly generous for dec14.** Median deficit by high-SNR bin:
   dec8 falls 0.0161→0.0094 (18→28 dB) then 0.0115 (30–40 dB); **dec14 is flat-then-RISING:
   0.0137, 0.0128, 0.0146, 0.0152, and jumps to 0.0419 at 30–40 dB (64 bursts).** A deficit that
   *grows* with SNR is the opposite of thermal and is the compression/high-amplitude fingerprint the
   prior itself flags in axis (c). The ~1% figure is best read as a **high-SNR plateau/median**, not a
   strict asymptotic SNR-independence — especially in dec14. The reported floor (per-aircraft median
   over smin≥22, which down-weights that thin top tail) is unaffected.
4. **dec14 is thin:** the floor rests on **11 aircraft** (smin≥22), 2 at high elevation. The bootstrap
   CI is honest but the point estimate is under-powered; at smin≥25 only 5–8 aircraft remain and the
   median drifts to 0.016. Consistent with the prior's "dec14 ~4× smaller, carries axis (c) less."

## Caveats carried forward (I concur)
- Attribution of the floor (hardware instrument vs per-burst multipath) is **unresolved** — single-
  sector WSW / low-el / ~40 km traffic makes SNR/range/el/az mutually collinear. The honest statement
  is an *empirical* ~1% coherence ceiling, not a proven *fundamental* limit or a proven mechanism.
- Baseline D (3.28–3.30 m ≈12λ) is uncertain but irrelevant to the (geometry-free, measured) floor.
- The synthetic null uses a Gaussian signal, not the exact ADS-B PPM pulse; the regression intercept
  (0.010) and the plateau (0.013) bracket the floor — both reported.

**Bottom line:** every headline number of the TRACK FLOOR study reproduces under a fully independent
reimplementation, and the floor survives a new finite-N falsification test. The clean
certification-null framing stands, with two refinements: drop the degenerate permute-1/SNR control,
and label dec14 as a high-SNR plateau (with a rising compression tail) rather than strictly
SNR-independent.
