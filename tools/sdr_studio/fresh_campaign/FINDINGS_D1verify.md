# Independent verification — fleet as a distributed frequency reference (hyp D1 / track-CFO)

**Verdict: CONFIRMED (dec8 positive; dec14 null), with one material statistical correction —
the prior headline CI was mis-computed and far too narrow.** This is an independent re-derivation
(`exp_D1verify.py`), not a rerun of `exp_cfo.py`: a different CFO estimator, an independently
coded FE/CV/bootstrap pipeline, and three adversarial checks the prior run lacked or got wrong.

## What was tested (pre-committed)
The prior claim: the ADS-B fleet blindly recovers a smooth ~1.2 ppm peak-to-peak receiver-LO
drift over dec8, cross-validated across held-out aircraft (leave-aircraft-out CV R²=+0.072,
"CI[+0.014,+0.086], excludes 0"), that vanishes under time-shuffle, is not a Doppler artifact,
is temporally coherent, and reproduces across disjoint fleet halves; dec14 weak/inconclusive.

Model: `CFO_b = L(t_b) + T_i + β·D_b + ε_b` (L = fleet-common time component; T_i = per-aircraft
fixed effect; D_b = range-rate Doppler predictor). Only the **shape of L(t)** is identifiable.
Headline metric: leave-**aircraft**-out CV R² (does L̂ learned on some aircraft predict the
Doppler-removed, per-aircraft-demeaned CFO fluctuations of *entirely held-out* aircraft?).

## Independent method (what differs from the prior)
- **CFO estimator:** per-channel FFT peak (NFFT=**8192**, vs prior 16384), estimated separately
  on ch1 and ch2 and **averaged** (prior summed `|X1|²+|X2|²`). This also yields the inter-channel
  disagreement `f1−f2` as a shared-LO diagnostic.
- **Pipeline:** two-way weighted-LS fixed effects, leave-aircraft-out 5-fold CV, range-rate
  Doppler, split-half, Allan dev — all re-coded from scratch.
- **Adversarial additions:** (A) a *proper* cluster bootstrap over aircraft; (B) a permutation
  null (hundreds of time-shuffles → p-value); (C) a per-aircraft **circular-shift** null that
  preserves each track's own autocorrelation but destroys cross-aircraft synchrony; (D) the
  inter-channel-agreement diagnostic.

## Estimator & shared-LO sanity (independent)
- Synthetic single-burst: bias ≤ ±11 Hz, RMS **147 / 129 / 115 Hz** at SNR 12 / 15 / 20 dB (prior
  139 / 121 / 107). Breaks down below ~10 dB (gate finds <2 % of bursts at 8 dB). Essentially the
  same estimator behaviour.
- Extraction yields **26 315 / 6 066** raw CFOs (dec8/dec14) — identical to the prior cache counts.
- **Inter-channel agreement (new):** median(f1−f2) = **−1.1 Hz** (dec8), **−3.2 Hz** (dec14);
  83–84 % of bursts within 500 Hz; median |f1−f2| ≈ 130 Hz among agreeing bursts. The two coherent
  channels independently report the **same carrier offset** → consistent with a single shared LO,
  the physical premise of the whole analysis. (This also localizes the ~10 % wrong-peak picks that
  the 3 kHz per-aircraft trim removes.)

## dec8 — every headline diagnostic reproduces
| quantity | prior (exp_cfo) | **independent (exp_D1verify)** |
|---|---:|---:|
| eligible bursts / aircraft | 17 914 / 83 | **17 657 / 83** |
| within-aircraft CFO σ | 504 Hz | **498 Hz** |
| Doppler β (shuffled) | +0.52 (−0.01) | **+0.50 (−0.00)** |
| leave-aircraft-out CV R² | +0.0717 | **+0.0551** |
| recovered drift (pp) | 1325 Hz = 1.22 ppm | **1414 Hz = 1.30 ppm** |
| corr(L̂_withDopp, L̂_noDopp) | 0.996 | **0.997** |
| L̂ explained by fleet-mean Doppler (R²) | 0.25 | **0.25** |
| L̂ lag-1 autocorr | +0.918 | **+0.908** |
| split-half-fleet corr (median, %>0) | +0.83, 92 % | **+0.881, 93 %** |
| Allan σ_y 30→240 s | 49→196 ppb | **47→188 ppb** (∝ τ) |
| synthetic positive control corr / CV R² | 0.975 / 0.232 | **0.998 / 0.259** |
| synthetic twin null CV R² | 4e-5 | **3.8e-3** (≈0) |

The common component is real: cross-validated on held-out aircraft, temporally coherent, split-half
reproducible, larger than and shape-invariant to the crude fleet Doppler, and its Allan deviation
rises ∝ τ (the free-running-oscillator drift signature). Positive and null synthetic controls both
pass. Bin-width insensitive (CV R² 0.056/0.055/0.053/0.017 at 20/30/60/120 s; permutation p=0.008
throughout). All values land within ~10–15 % of the prior — a solid independent reproduction.

## dec14 — independently a NULL (agrees with the prior's "not reproduced")
CV R² = **+0.0008**; time-shuffle p = **0.34**; circ-shift p = **0.76**; split-half corr median
**−0.05** (frac>0 = 0.45); corr(L̂_withD, L̂_noD) = **−0.16**. No fleet-common drift is recoverable
over the 288 s window. This matches the prior's own conclusion that dec14 does not reproduce. So
**D1 is a single-session (dec8) phenomenon**, not a cross-session-reproduced one.

## Adversarial findings — where the prior overstated its confidence
1. **The prior "bootstrap over aircraft CI[+0.014,+0.086]" is NOT an aircraft bootstrap.** Reading
   `exp_cfo.py`: its bootstrap loop only varies `leave_ac_out_cv`'s `rng_seed`, which merely
   reshuffles the 5-fold partition of the **identical** aircraft set — the data never changes. That
   interval reflects fold-partition jitter, not aircraft-sampling uncertainty, so it is far too narrow.
   My proper cluster bootstrap (resample aircraft with replacement) gives, for dec8:
   - leak-free (duplicate copies kept in the same CV fold): **median +0.044, 95 % CI [+0.000, +0.262]**
   - leaky (duplicates may split folds; anti-conservative): median +0.089, CI [+0.001, +0.363]
   Both are **3–4× wider** than the prior's band and have a lower bound essentially **at zero**. So
   the *magnitude* of the effect — and the headline "1.2 ppm" with its tight CI — is much less certain
   than reported. **What does survive:** 100 % of bootstrap replicates are positive, and the sign is
   robust.
2. **Significance holds under a clean, leakage-free permutation test.** Hundreds of independent
   time-shuffles give a null that almost never reaches the real value: dec8 permutation **p = 0.0033**.
   This is the honest basis for "CV R² > chance" (not the mis-computed CI).
3. **The sharper circular-shift null tempers the headline.** Rotating each aircraft's own
   time-ordered CFO series preserves its within-track autocorrelation while destroying cross-aircraft
   synchrony. dec8 real CV R² (0.055) sits at the ~97th percentile (**p = 0.027**), but this null's
   own tail reaches **0.095 > 0.055** — i.e. within-track autocorrelation alone can, by chance,
   manufacture a "common" component as large as the real one. The simple time-shuffle null the prior
   relied on is too easy (it also destroys autocorrelation, giving an over-optimistic p). The effect
   is significant but **modest**, and this is its honest ceiling.
4. **Point estimate is lower** in my hands (0.055 vs 0.072) — within estimator/seed variation, not a
   contradiction.

## Confounds considered
- **Single-sector Doppler collinearity (the decisive risk):** addressed as by the prior and
  independently confirmed — L̂ is shape-invariant to Doppler removal (corr 0.997), only ~25 %
  collinear with aggregate fleet Doppler, 3× its swing (455 Hz), and the held-out-aircraft CV uses
  aircraft with *different* individual Dopplers. Caveat retained: the Doppler predictor is crude
  (CPR range-rate, not velocity messages; β diluted to 0.50), so a residual fleet-synchronized
  Doppler/geometry component cannot be fully excluded — "receiver-LO drift" is the most parsimonious,
  not the proven, reading of L(t). This does not affect the *existence* of a fleet-common time signal,
  only its physical attribution.
- **Effective-sample-size inflation:** the CV R² "n" is bursts (~17 k), but independent information is
  ~40 bins × 83 aircraft. The permutation and cluster-bootstrap tests above are aircraft/time-level
  and are what the significance rests on — not the burst count.

## Honest-null framing
dec8 is a genuine positive: a blind, fleet-aggregate recovery of a smooth sub-ppm-scale common
frequency drift, significant under a leakage-free permutation test and reproducible across disjoint
fleet halves. dec14 is a clean null. The correction is quantitative, not directional: the phenomenon
and all its supporting controls reproduce; the prior simply reported a confidence interval that was
far too tight, and the fair (circular-shift) null shows the effect is real but modest.

## Reproduce
```
cd tools/sdr_studio
python3 fresh_campaign/exp_D1verify.py     # extracts CFO (caches cfo_cache_D1verify_<rec>.npz),
                                           # prints all numbers, writes D1verify_results.json  (~8 min first run)
python3 fresh_campaign/fig_D1verify.py     # writes fig_D1verify.png
```
Deterministic (SEED=20240). First run re-reads raw IQ (~25 s/session); subsequent runs use the cache.
```
