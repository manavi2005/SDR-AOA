# FINDINGS_frontendIV — Independent verification of the front-end metrology headline (B1 + B5)

**Track:** NOISE (instrument certification, not geometry/AoA).
**Scope:** Independent re-check of `exp_frontend.py`'s core claim — a reproducible, geometry-independent
inter-channel **noise correlation** on the coherent 2-channel 1090 MHz SDR (B1), plus the B5 passband /
IQ-image certifications. Re-implemented from the raw IQ with a *different* method and a *different* seed
(`SEED=7`, prior used `20261229`). I read the prior script to learn the protocol, then wrote my own.

**Verdict: CONFIRMED** (and, on one point, *strengthened*). The headline reproduces almost exactly, is
internal (not external RF), broadband (not a spur), geometry-independent, and survives every negative
control. One prior caveat is *refuted in the finding's favour*: the coupling is fully stationary, not
"inflated by a burst-synchronous transient."

---

## Hypothesis & pre-registered metric
- **H-B1 (the claim under test):** the two front-ends are NOT independent — the pooled **coherent**
  complex noise correlation `rho = Σ_w Σ_i conj(n2)·n1 / sqrt(Σ|n1|² Σ|n2|²)` over mean-subtracted,
  outlier-clipped noise samples is far above the finite-sample null and has a *stable phase*.
- **Metric decided before looking:** pooled coherent `|rho|` and its phase; per-aircraft bootstrap CI;
  significance vs an **ESS-correct** MC null; the finding must (a) survive a negative control that
  destroys sample alignment, (b) be internal (fixed phase; not external co-channel sky RF), and (c)
  reproduce across dec8/dec14.
- **H-B5a/b (certifications):** per-channel non-circularity `kappa=|Σn²|/Σ|n|²` → IRR; passband
  amplitude match via the noise PSD ratio. A clean null here is a *positive* deliverable.

## Method (independent — does not import prior logic)
Three noise-region definitions, to separate a *stationary* coupling from *burst contamination*:
- **OFF** — windows read **3000 samples (1.25 ms) BEFORE** each decoded burst, then filtered to
  burst-free (peak/median power `< 40`). Zero burst-leakage is possible here. This is the clean
  stationary estimate the prior never isolated (its "pre-burst" region was a tiny, biased subset).
- **POST** — in-window noise *after* the burst (this is essentially the prior's dominant region).
- **PRE** — in-window noise *before* burst onset (small, biased).
Balanced sampling: ≤30 bursts/aircraft, **all** aircraft. dec8: 1798 clean OFF windows / 127 aircraft;
dec14: 696 / 57. Per-aircraft accumulators → bootstrap over AIRCRAFT (never leave-burst-out).

## Strongest conventional baseline (the null)
Not a strawman `sqrt(3/N_raw)`. The noise is **nearly white** (measured complex autocorrelation
lag-1 ≈ 0.21, decaying; `ess_factor ≈ 0.80`), so I built an **ESS-correct MC null** by generating
independent two-channel noise *coloured to the measured autocorrelation* and pooling to the same sample
count. Null 95% floor: **dec8 0.0014, dec14 0.0023.** The measured effect is ~**140×/64×** the floor.

## Key numbers (independent)
| quantity | dec8 | dec14 | prior headline |
|---|---|---|---|
| **OFF |rho| (burst-free, cleaned)** | **0.195** `CI95 0.192–0.199` (127 ac) | **0.146** `CI95 0.137–0.155` (57 ac) | — |
| **OFF |rho| (UNFILTERED, all windows)** | **0.1846** | **0.1347** | **0.184 / 0.134** ✔ matches to 3 dp |
| OFF coherent phase | **−57°** | **−41°** | −56° / −40° ✔ |
| POST |rho| (prior-like region) | 0.194 (−57°) | 0.152 (−41°) | 0.184 / 0.134 |
| ESS MC null 95% floor | 0.0014 | 0.0023 | 0.00043 / 0.00091 (raw-N) |
| **IRR ch1 / ch2** | 59.7 / 57.7 dB | 61.2 / 58.3 dB | 53.8/58.8 ; 53.9/67.9 |
| passband noise-PSD ripple | 0.99 dB rms | 0.58 dB rms | 0.82 / 0.50 ✔ |

**Shared-power reading:** for the common-mode model `n = √(1−f²)·indep + f·c`, `|rho| = f²` = common
**power** fraction ⇒ ~**19% (dec8) / 14% (dec14)** of each channel's noise power is shared. Consistent
with the prior's "~13–18%".

## Controls
- **Positive — shared-noise injection:** inject common amplitude `f`; recover `|rho|` = `f²`:
  f=0.2→0.042 (exp 0.040), f=0.3→0.092 (exp 0.090). Estimator unbiased above its floor. **PASS.**
- **Positive — IQ-imbalance injection:** injected IRR 20/30/40/50 dB recovered 20.1/30.0/40.1/50.0 dB.
  **PASS.**
- **Positive — reused `adsb_beam_response.synth_control()` anchor:** high-SNR phase err 0.5°, combining
  gain **+2.92 dB** (recovers the known +3 dB). **PASS.**
- **Negative — cross-window shuffle:** aligned 0.187/0.145 → shuffled **0.0015/0.0024** (floor). **PASS.**
- **Negative — ch2 time-reversal** (destroys sample alignment, preserves spectra): **0.0015/0.0031.** **PASS.**
- **Negative — CROSS-SESSION pairing** (dec8 ch1 × dec14 ch2): **0.0047** (floor). Proves the coupling is
  within-recording, not a code artifact. **PASS.**

## Adversarial checks (leakage / collinearity / confounds)
- **Burst-signal leakage (prior's main un-isolated risk):** eliminated by construction — OFF windows sit
  1.25 ms before any decoded burst and still give |rho| = 0.19/0.15. **Not burst leakage.**
- **External co-channel RF (a confound the prior did not test):** split OFF windows by co-channel content.
  |rho| is **HIGHEST in the QUIETEST** windows (dec8 0.212 quiet → 0.171 co-channel; dec14 0.160 → 0.123)
  and the phase stays fixed. External sky RF (many azimuths → random inter-channel phase) would do the
  **opposite** and could not hold a fixed phase. **External RF ruled out → internal common-mode.**
- **Phase stability across the session** (internal vs external): dec8 thirds −57°/−57°/−56° (stable to
  ~1° over 1171 s); dec14 −37°/−38°/−52°. Fixed phase ⇒ internal.
- **Spur vs broadband:** coherent cross-power peak-bin fraction 0.003/0.010 (no single bin dominates);
  MSC is a broadband carpet ~0.05 above the 1/N floor. **Broadband common-mode, no discrete LO spur.**
- **Near-DC/LO artifact:** high-pass (|f|>5 kHz) barely changes dec8 (0.195→0.181); dec14 drops to 0.108
  (a modest low-freq component). So the dec8 coupling is genuinely broadband (not "low-frequency").
- **ESS inflation of significance:** handled — noise is ~white, floor still 140×/64× below the effect.
- **Collinearity (single-sector WSW, low-el traffic):** corr(|rho|, SNR) ≈ 0.04–0.07; corr(|rho|, el) ≈
  −0.03/0.02; the hi-el dec8 tail is not distinguishable. Coupling is **geometry-independent**.

## Cross-session reproducibility (the hardware-vs-airframe discriminator)
Present and strong on **both** days (|rho| 0.18/0.13 unfiltered, phase −57°/−41°), magnitude and phase
differ between sessions (plausibly re-cabling/gain). B5 reproduces: IRR >50 dB and passband ripple ~0.6–1
dB both days. This is an **instrument property**, not an airframe effect.

## Discrepancies with the prior report
1. **Stationary magnitude — a refinement that strengthens the claim.** The prior reported a "conservative"
   *stationary* pre-burst |rho| of only ~0.11/0.05 and flagged (caveat 2) that the full 0.18/0.13 "mixes
   a stationary coupling with a burst-synchronous transient." My clean off-burst measurement (no burst
   within 1.25 ms) gives **0.185/0.135 — equal to the full-window number**. The prior's low 0.11 was an
   artifact of its tiny biased pre-region. **There is no evidence of a burst-synchronous inflation; the
   coupling is fully stationary at ~0.19/0.14.**
2. **IRR values** differ in detail (I get a fairly uniform 57–61 dB; prior got ch1 ~54, ch2 59–68) because
   IRR is measured on a different region/sample and is sensitive to residual tones. Both **certify >50 dB
   image rejection** — same qualitative conclusion.
3. **MSC argmax frequency** differs (mine 65/213 kHz vs prior −37.5/−9 kHz) but both are floor-level
   broadband; the argmax of a flat MSC carpet is not meaningful. No substantive disagreement.

## Honest caveats
- "Internal common-mode" is demonstrated *relative to external sky RF and to all alignment controls*; the
  definitive separation of internal-coupling vs a common external broadband source still needs a
  **terminated-input (50 Ω) bench capture** (as the prior also noted). My quiet-window and fixed-phase
  evidence makes internal coupling by far the most likely, but not proven at the electronics level.
- The coupling **does** limit downstream methods that assume independent inter-channel noise (beamforming
  noise floor, MRC gain bound): ~14–19% shared noise power is a real, measured constraint.
- RX3 excluded (independently clocked), per provenance.

## Reproduction
```
cd tools/sdr_studio
python3 fresh_campaign/exp_frontendIV.py      # ~12 s; prints all numbers
# outputs: fresh_campaign/fig_frontendIV.png, fresh_campaign/frontendIV_results.json
```
Per-hypothesis: **H-B1 CONTRADICTED** (independence refuted — coupling real, internal, reproduced);
**H-B5a / H-B5b CERTIFIED** (clean nulls = positive deliverables). Overall verdict: **CONFIRMED**.
