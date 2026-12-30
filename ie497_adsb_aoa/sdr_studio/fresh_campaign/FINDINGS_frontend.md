# FINDINGS — Front-end metrology / certification (Track NOISE, hyps B1 + B5)

**Instrument:** coherent two-channel SDR, 1090 MHz, FS = 2.4 MSPS, SC16.
**Data:** `features_rich.json` eligibility → raw IQ bounded reads (dec8 rx1/rx2, dec14 rx1/rx2).
RX3 excluded (independently clocked, per PROVENANCE).
**Repro:** `cd tools/sdr_studio/scripts/blindloc && python3 ../../fresh_campaign/exp_frontend.py`
Deterministic (SEED=20261229). Outputs: `fig_frontend.png`, `frontend_results.json`.

This is a **front-end characterisation**, not a geometry/AoA experiment. All quantities are
instrument properties measured from the clear noise regions (B1) and burst spectra (B5).

---

## Pre-registered hypotheses & metrics (fixed before looking at the numbers)

- **H-B1 (independence/isolation):** the two front-ends are independent — the stable
  (coherent-pooled) complex noise correlation `|rho_coh|` is indistinguishable from the
  finite-sample null floor, certifying isolation > X dB. *A clean null was the hoped-for positive.*
- **H-B5a (passband match):** channels spectrally matched — transfer `|H21(f)|` ripple small
  (certify < X dB) and residual phase after group-delay removal small (certify < Y deg).
- **H-B5b (IQ image):** each channel image-rejection IRR > Y dB.
- **Reproducibility:** all three reproduce across dec8 vs dec14 (instrument property).

Metrics: B1 `rho_pool = Σ n1·conj(n2)/√(Σ|n1|²·Σ|n2|²)` over mean-subtracted, 6·MAD-cleaned
noise samples (≥200/burst) pooled across bursts; B5a `H21(f)=<X2·conj(X1)>/<|X1|²>` on
high-coherence bursts (phase-aligned per burst to remove the per-burst AoA phase) plus the
noise-PSD ratio `PSD2/PSD1`; B5b non-circularity `kappa = |Σ n²|/Σ|n|²` per channel,
`IRR = −20·log10(kappa/2)`.

---

## Controls (all validated)

| control | result | reading |
|---|---|---|
| Null MC (independent circular noise) vs analytic `√(3/N)` | N=200: MC 0.122 / analytic 0.1225; N=2e5: MC 0.0041 / analytic 0.0039 | floor estimator correct, scales 1/√N |
| Shared-noise **positive** (common fraction f) | f=0.2 → \|rho\| 0.042 (exp f²=0.04); f=0.3 → 0.093 (exp 0.09) | detects coupling above the ~0.02 (N=2000) floor |
| IQ-imbalance **positive** (inject known IRR) | 20→20.1, 30→30.0, 40→40.0, 50→49.5 dB | IRR estimator unbiased 20–50 dB |
| Cross-burst/cross-aircraft **shuffle** (negative) | aligned 0.175/0.145 → shuffled **0.0009/0.0008** (at floor) | the correlation is *time-aligned & real* |
| `synth_control()` harness anchor | phase err 0.4°, gain +2.9 dB | pipeline sound (recovers +3 dB) |

---

## B1 — RESULT: channels are NOT noise-independent (independence hypothesis CONTRADICTED)

| | dec8 | dec14 |
|---|---|---|
| bursts / pooled noise samples | 24 580 / 16.1 M | 5 639 / 3.64 M |
| **coherent `|rho_coh|`** (CI95, bootstrap over aircraft) | **0.184 [0.180, 0.188]** | **0.134 [0.127, 0.140]** |
| MC/analytic null 95% floor | 0.00043 | 0.00091 |
| ratio measured/floor | **≈ 430×** | **≈ 150×** |
| shuffle negative control | 0.0009 | 0.0008 |
| per-aircraft median \|rho\| (IQR) | 0.186 (0.173–0.208) | 0.141 (0.123–0.166) |
| **inter-channel isolation** | **14.7 dB** (amp) / common-power fraction ≈ 18% | **17.5 dB** / ≈ 13% |
| rho phase | −56° | −40° |

The common noise is ~7–9 dB below each channel's own noise floor (≈13–18% of per-channel
noise power is shared). The MSC spectrum is **broadband** (peak 0.058 @ −38 kHz dec8 / −9 kHz
dec14, **no narrow spur**, low-frequency emphasis) → common-mode supply/ground/LO coupling,
not a discrete LO reference spur.

### Why this is real, not an artifact (robustness battery)
- **Shuffle:** pairing ch1 from one burst with ch2 from a *different burst/aircraft* collapses
  `|rho|` from 0.175 → 0.0009 (at floor). The correlation is strictly *simultaneous*.
- **Guard-distance sweep** (push noise region away from the burst): dec8 g200→g350→g450 =
  0.184 → 0.178 → 0.175 (flat); dec14 0.134 → 0.131 → 0.127. **Rules out burst-signal leakage**
  (leakage would decay toward the floor).
- **Clip sensitivity** (3/6/12·MAD outlier rejection): dec8 0.182 / 0.184 / 0.170 — stable, so
  it is not a few stray co-channel pulses.
- **Collinearity / geometry-independence:** corr(\|rho\|, SNR) = −0.036, corr(\|rho\|, el) = 0.005;
  high-elevation tail (el > 30°, n=143) mean\|rho\| 0.214 vs low-el 0.218 — identical. It does
  **not** depend on geometry (the collinearity caveat is thus moot for this instrument claim).
- **Independent code-path cross-check** (fresh script, pre-burst noise only): coherent
  \|rho\| = 0.126, stable across the three time-thirds of the session (0.16 / 0.13 / 0.15).
- **Cross-session:** present on *both* days (0.18 and 0.13) — reproduces as an instrument property.

### Stationary vs burst-synchronous decomposition
Pre-burst-only \|rho\| = 0.111 (dec8) / 0.054 (dec14) at phase ≈ 0°; post-burst-only = 0.189 /
0.138 at phase ≈ −56°. There is a **stationary common-mode coupling** (the conservative,
cleanest number: ~0.11 / 0.05, still 60–260× the floor) **plus a burst-synchronous post-pulse
component** with a distinct phase that survives coherent averaging (hence *not* the signal's
own AoA-phase ringing, which would wash out). The latter is consistent with a shared
supply/AGC/reference transient triggered by the strong pulse.

---

## B5a — RESULT: passband MATCHED (clean certification)

| | dec8 | dec14 |
|---|---|---|
| amplitude ripple (noise PSD ratio, ±1 MHz) | **0.82 dB rms** / 3.7 dB max | **0.50 dB rms** / 2.4 dB max |
| amplitude ripple (signal transfer core) | 1.20 dB rms | 1.18 dB rms |
| **phase residual** after group-delay removal (signal core ~145 kHz) | **0.07° rms** / 0.13° max | **0.12° rms** / 0.24° max |
| differential group delay | ≈ 0 ns | ≈ 0 ns |

**Certification:** channels spectrally matched to **< 1 dB rms amplitude** across the usable
±1 MHz band and **< 0.2° rms phase** with negligible differential group delay, reproducibly on
both sessions. (Note: the per-burst phase alignment was essential — naively averaging `H21`
across bursts washes out the phase because each burst carries a ~uniform absolute AoA phase.)

## B5b — RESULT: image rejection HIGH (clean certification)

| IRR | dec8 | dec14 |
|---|---|---|
| ch1 | **53.8 dB** | **53.9 dB** |
| ch2 | 58.8 dB | 67.9 dB |

kappa (0.004 / 0.002) sits 6–7× above the finite-sample floor → these are **real measured**
image-rejection values, not lower bounds. ch1 is identical across sessions (54.0 ± 0.1 dB);
ch2 varies (59–68 dB). **Certification: IRR ≥ 54 dB** both channels, both sessions — excellent
for a direct-conversion SDR. DC (LO self-mixing) offset is small: −80 to −83 dBFS per channel.

---

## Verdict

- **H-B1 — CONTRADICTED.** The channels are *not* noise-independent: a robust, reproducible,
  geometry-independent inter-channel noise correlation of \|rho\| ≈ 0.13–0.18 (isolation only
  ~15–18 dB; ~13–18% common-mode noise power). Hoped-for independence null did not hold.
- **H-B5a — CERTIFIED** (certification-null = positive deliverable): passband matched to
  < 1 dB / < 0.2°, group delay ≈ 0, reproducible.
- **H-B5b — CERTIFIED:** image rejection ≥ 54 dB, reproducible (ch1 rock-stable).

**Consequence:** downstream AoA/beamforming that assumes independent channel noise is
optimistic — the ~13–18% common-mode floor cannot be averaged away by combining channels, and
inflates per-burst coherence. Good news: the channels are amplitude/phase matched and
well-imaged, so calibration of the *transfer* is clean; the limitation is the shared *noise*.

## Honest caveats
1. **Internal coupling vs common external source not fully separable** from in-band captures.
   Evidence favouring *internal* common-mode: reproduces across two different days; broadband
   low-frequency-emphasised MSC (not a DOA-dependent carrier); geometry-independent. The
   definitive test is a **terminated-input (50 Ω) bench capture** — any residual correlation is
   then purely internal. → `worth_verifying = true`.
2. The full-window \|rho\| (0.18/0.13) mixes a stationary coupling (pre-burst, ~0.11/0.05) with a
   burst-synchronous transient (post-burst); the transient's mechanism is not isolated here.
3. Magnitude/phase differ between sessions (0.18 vs 0.13; −56° vs −40°) — qualitatively
   reproducible, not identical (plausibly re-cabling/gain/environment differences).
4. B5a phase match certified only over the ~145 kHz signal-core band (where ADS-B has SNR);
   amplitude match over ±1 MHz.
5. RX3 excluded (independently clocked).
