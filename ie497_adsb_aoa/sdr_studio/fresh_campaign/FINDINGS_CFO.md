# TRACK CFO — the aircraft fleet as a distributed frequency reference (hyp D1)

**Verdict: POSITIVE (dec8), single-session; cross-session NOT independently reproduced (dec14 weak/null).**
Worth independent reproduction: **yes**.

## Hypothesis & metric (pre-committed)
Each ADS-B burst's carrier-frequency offset decomposes as
```
CFO_b = L(t_b) + T_i + beta * D_b + eps_b
```
- `L(t)` — receiver LO/clock offset **common to all aircraft** at time t (the quantity of interest: its *drift*).
- `T_i`  — per-aircraft fixed effect (transmitter offset, confounded with mean LO & mean Doppler).
- `D_b`  — per-burst Doppler predictor (Hz) from ADS-B slant-range rate; coefficient `beta` free (physical `beta≈+1`).
- `eps_b`— residual.

`L(t)` and `{T_i}` are confounded by an additive constant, so only the **shape of `L(t)` (the drift)** is
identifiable — which is exactly the Allan-deviation-like stability measure asked for. **Headline metric:**
leave-**aircraft**-out cross-validated R² (does `L̂(t)` learned from one set of aircraft predict the
CFO time-structure of *held-out* aircraft?), plus split-half-fleet reproducibility of `L̂(t)`.

## The CFO estimator (the cached `cf` is unusable)
The cached `cf` (phase-slope over masked pulse samples) is **PPM-harmonic-locked**: it differences
*index-non-adjacent* on-samples across OOK gaps, so it quantizes to bit-clock harmonics — std ~157 kHz,
range ±1.1 MHz. Unusable.

New estimator `cfo_fft`: ADS-B is OOK/PPM, so the on-off envelope has a strong **DC term** that places the
dominant spectral line at the carrier (bit-rate harmonics land at ±1 MHz, far away). Per channel: remove DC
(kills the SDR DC spur), gate the burst region, Hann-taper, zero-padded FFT (NFFT=16384), sum
`|X1|²+|X2|²` (both channels share the LO → same CFO), parabolic-interpolate the log-magnitude peak.
Unambiguous to ±FS/2 = ±1.2 MHz.

**Synthetic single-burst validation** (injected CFO, OOK burst, matched noise): bias ≤ +6 Hz for SNR ≥ 10 dB;
RMS error 139 / 121 / 107 Hz at SNR 12 / 15 / 20 dB. On real bursts, within-aircraft scatter after cleaning
is **504 Hz** (dec8) / 506 Hz (dec14) — i.e. per-aircraft CFO is stable to a few hundred Hz, physically sane.

**Cleaning:** quality gate (coh≥0.8, SNR≥10 dB, peak prominence≥50, 2<range<200 km) then robust
per-aircraft trim `|CFO − median| > 3 kHz` — this removes **9.5 %** (dec8) / 8.6 % (dec14) of bursts that are
gross wrong-peak picks (collisions / noise peaks, tens of kHz off). The 3 kHz gate cannot touch the sub-kHz
common-drift signal and is not circular (it keys on each aircraft's own center, never on `L(t)`).
Eligible: **17 914 bursts / 83 aircraft** (dec8, 1171 s); 4 232 / 38 (dec14, 288 s).

## Baseline
Strongest conventional baseline = per-aircraft mean + Doppler regressor with **no** common term
(`L≡0`). The test is whether adding a fleet-common `L(t)` improves *held-out-aircraft* prediction.

## Positive control (inject a known time-varying LO drift)
Reuse the **real dec8 (aircraft, time) schedule**; inject a known `L_true(t)` (ramp + sinusoid, 300 Hz
amplitude) common to all aircraft, random per-aircraft TX offsets (±30 kHz), per-aircraft Doppler trends,
and matched 120 Hz per-burst noise. The same decomposition recovers it: **corr(L̂, L_true)=0.975,
RMSE=22 Hz, beta=+0.98, CV R²=0.232.** Twin **NULL** (no drift injected): **CV R²=0.00004, drift pp 55 Hz**
— the pipeline does not manufacture drift.

## Negative controls
- **Time-shuffle** (permute burst→bin, destroy simultaneity): dec8 CV R² 0.072 → **0.0001**. The signal
  lives entirely in real time-alignment.
- **Doppler-shuffle**: beta +0.524 → **−0.005** (dec8). The Doppler term is a genuine fit, not an artifact.

## Real-data result
| | dec8 (1171 s) | dec14 (288 s) |
|---|---:|---:|
| within-aircraft CFO scatter | 504 Hz | 506 Hz |
| Doppler beta (physical ≈ +1) | **+0.52** (shuf −0.01) | **+1.17** |
| **leave-aircraft-out CV R²** | **+0.072**  CI[+0.014,+0.086] | +0.006  CI[+0.002,+0.025] |
| time-shuffle CV R² | 0.0001 | 0.0012 |
| recovered drift (pp) | **1325 Hz = 1.22 ppm** | 232 Hz = 0.21 ppm |
| `corr(L̂_withDopp, L̂_noDopp)` | **0.996** | −0.008 |
| `L̂` explained by fleet-mean Doppler (R²) | 0.25 | 0.39 |
| `L̂(t)` lag-1 autocorr (smoothness) | **+0.918** | +0.556 |
| split-half-fleet `L̂` corr (median, 60 splits) | **+0.83** IQR[+0.53,+0.91], 92 % >0 | +0.35 IQR[+0.18,+0.52] |
| Allan dev σ_y(τ): 30 s → 240 s | 49 → 196 ppb | 43 → (76) ppb |

**dec8 is a clean positive.** The fleet-common component recovers a **smooth ~1.2 ppm peak-to-peak LO drift**
over the 20-minute recording that (i) is cross-validated across held-out aircraft (CV R² CI excludes 0 and is
flat over 20–60 s bins), (ii) vanishes under time-shuffle, (iii) is **not** a Doppler artifact — its shape is
invariant to Doppler removal (corr 0.996) and is 3× larger than the entire fleet-Doppler swing (455 Hz), (iv)
is temporally coherent like a real oscillator (lag-1 autocorr 0.92), and (v) reproduces between two **disjoint
halves of the fleet** (corr 0.83, 92 % of splits positive). The Allan deviation rises as σ_y ∝ τ (49→196 ppb,
τ 30→240 s) — the classic free-running-oscillator frequency-drift signature (no GPSDO), with the 30 s value a
floor set partly by estimation noise.

**dec14 does not independently reproduce it.** Over only 288 s the common component is small (0.21 ppm), its
shape flips entirely when Doppler handling changes (corr −0.008), its smoothness barely exceeds shuffle, and
split-half corr (0.35) is far below dec8. Treat dec14 as **inconclusive / consistent with a quieter oscillator
over a 4× shorter window** — not a contradiction, since LO thermal state is session-specific hardware (the task
anticipated this).

## Alternative explanations tested
- **Residual fleet-correlated Doppler** (single-sector WSW collinearity): the decisive risk. Ruled out for
  dec8 — `L̂` shape is invariant to Doppler correction (0.996), only 25 % collinear with aggregate Doppler,
  and 3× its magnitude; held-out-aircraft CV (different individual Doppler, same `L`) still succeeds.
- **SNR-driven estimator bias masquerading as drift**: estimator bias is ≤6 Hz (SNR≥10) with ~0 systematic
  trend; cannot produce a smooth 1.3 kHz excursion. SNR filtering + bin-width insensitivity confirm.
- **Binning noise**: the twin synthetic NULL and time-shuffle both return flat `L̂`; the real `L̂` autocorr
  0.92 is far above noise.

## Honest caveats
- Single-session positive (dec8); dec14 too short to confirm. Not a cross-session-reproduced phenomenon.
- Doppler predictor is crude (range-rate from CPR positions, not velocity messages) → beta diluted to 0.52;
  ~25 % of the dec8 drift shape is collinear with aggregate fleet Doppler, so the 1.22 ppm pp is an upper-ish
  estimate of the pure-LO component (lower bound ≳ 0.9 ppm after that collinearity).
- Only the drift *shape* is identifiable, not the absolute LO offset (confounded with mean TX offset).
- 30 s Allan point includes estimation-noise floor; the σ_y∝τ trend (not the absolute short-τ value) is the
  physics claim.
- CV R² is small in absolute terms (0.07): per single aircraft the drift is minor vs 500 Hz per-burst noise;
  the result is a *fleet-aggregate* measurement, which is the whole point of a "distributed" reference.

## Reproduce
```
cd tools/sdr_studio
python3 fresh_campaign/exp_cfo.py        # extracts CFO (caches cfo_cache_<rec>.npz), prints all numbers, writes cfo_results.json
python3 fresh_campaign/make_fig_cfo.py   # writes fig_cfo.png
```
Deterministic (SEED=12345). First run re-reads raw IQ (~2 min); subsequent runs use the cache.
