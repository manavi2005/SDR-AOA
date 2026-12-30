# Fresh-perspective campaign — consolidated research report

*A new interdisciplinary lab inherited the coherent two-channel 1090 MHz SDR recordings and asked a
different question: not "where are the aircraft?" but "what can thousands of cooperative transmitters
teach us about **this instrument and its environment**?" Eight blind specialists proposed 39 hypotheses;
a skeptic collapsed them to a distinct, feasible set; four were executed with full controls and each was
**independently reproduced from scratch**. Nothing committed/pushed.*

## The reframing that drove everything
The audit found the system is **coherent per burst** (median |γ| = 0.96) even though the across-message
inverse geometry is ill-posed. So the fruitful questions are about **what the instrument is unexpectedly
good at** — using the fleet to characterize the receiver — rather than another localization attempt.

## Results (every major result classified; corrected numbers used throughout)

### 1. Inter-channel noise coupling — the "coherent" SDR's channels are NOT noise-independent  ·  **INDEPENDENTLY VERIFIED (positive)**
The two front-ends share **~13–18 % of their noise power**: complex inter-channel noise correlation
**|ρ| = 0.185 (dec8) / 0.135 (dec14)**, i.e. inter-channel **isolation only ~15–18 dB**, broadband
common-mode (no discrete LO spur). Measured on clear noise regions; **140–430× above** the finite-sample
independence floor. The independent verifier reproduced it with a different method/seed and **strengthened
it**: a burst-free window ≥1.25 ms before any pulse gives the *same* 0.185/0.135 (so it is a **stationary**
coupling, not burst ringing), and it is *highest in the quietest windows* (rules out external co-channel RF).
- *Why it matters:* delay-and-sum / MRC beamforming and most AoA estimators assume **independent** per-channel
  noise; ~15–18 dB isolation caps the achievable coherent-combining and noise-whitening gain. This is a
  concrete, actionable instrument property that was not expected.
- *Controls:* shuffle → |ρ| collapses to the 0.0009 floor; cross-aircraft channel swap → |γ| 0.98→0.11;
  synthetic shared-noise injection recovered (f=0.2→|ρ|²=0.04 as predicted). Cross-session: present both days
  (qualitatively reproducible; magnitude/phase differ, plausibly re-cabling).
- *Honest caveat / what a skeptic challenges:* in-band captures **cannot separate internal common-mode from a
  common external broadband source**. The definitive discriminator is a **terminated-input (50 Ω) bench
  capture** — a hardware experiment (see HARDWARE_PLAN). So "internal coupling" is **preliminary**; the
  *detection* of coupling is verified.

### 2. Passband / IQ-image certification — the channels are well-matched  ·  **INDEPENDENTLY VERIFIED (certification)**
Passband **matched to <1 dB amplitude and <0.2° phase with ~0 differential group delay** over the signal
core; **IQ image rejection ≥54 dB** (ch1 identical across sessions, 53.8/53.9 dB; ch2 59/68 dB). Positive
control: injected IRR 20–50 dB recovered to ≤0.5 dB. A clean, reusable instrument spec.

### 3. The fleet as a distributed frequency reference — blind recovery of the receiver's LO drift  ·  **VERIFIED on dec8; cross-session PRELIMINARY**
Decomposing each burst's carrier-frequency offset into {receiver-LO common term + per-aircraft Doppler +
per-aircraft TX offset}, the **fleet blindly recovers a smooth ~1.2–1.3 ppm peak-to-peak receiver-LO drift**
over the 20-minute dec8 recording. It is cross-validated on **held-out aircraft**, **vanishes under
time-shuffle** (permutation p = 0.0033), is **not a Doppler artifact** (corr 0.997 with/without Doppler
removal; 3× the fleet-Doppler swing), is **temporally coherent** (lag-1 autocorr 0.92), **reproduces across
disjoint halves of the fleet** (corr 0.83), and shows an **Allan deviation σ_y ∝ τ** (49→196 ppb over
τ = 30→240 s) — the classic free-running-oscillator frequency-drift signature. A shared-LO diagnostic
(inter-channel median Δf = −1.1 Hz) confirms both channels ride the same LO.
- *Correction applied (from the verifier):* the first agent's CI **[+0.014, +0.086] was mis-computed** (it
  jittered the CV fold partition, not an aircraft bootstrap — too narrow by 3–4×). The **proper cluster
  bootstrap** still clears zero (all replicates positive, perm p = 0.0033) but with a **lower bound near
  zero**, so the effect is real but modest; CV R² ≈ 0.055–0.07.
- *Cross-session:* **not reproduced** — dec14 is only 288 s (4× shorter) and inconclusive. So the *method*
  is verified; the *phenomenon* is a single-session positive and the oscillator state legitimately differs by
  session. Classified **preliminary** pending a longer second recording.
- *Novelty:* using a cooperative-transmitter fleet as a zero-equipment reference to measure the receiver's own
  oscillator stability (Allan deviation) is the genuinely new application here.

### 4. The inter-channel coherence floor — a clean ~1 % hardware certification  ·  **INDEPENDENTLY VERIFIED (certification-null)**
A real, **SNR-independent inter-channel coherence floor of ~1 %** (ceiling |γ|∞ ≈ **0.987 dec8 / 0.985
dec14**; SNR→∞ regression intercept 0.010/0.012). It is **cross-session reproducible including on the one
shared airframe** (aba30b: 1.37 %/1.65 %) → tracks **hardware/propagation, not airframe**; **temporally white**
burst-to-burst (flat phase structure function; no slow LO/propagation drift); and **does not lock to pointing
direction** (elevation ≈ 0; azimuth correlation *sign-flips* across sessions = single-sector artifact).
Residual per-burst phase jitter ~18–23° is **non-thermal** (thermal floor ~0.8° by injector) but its
instrument-vs-propagation origin is not separable with this geometry. The verifier reproduced every headline
number to ~1e-5 with a from-scratch estimator.
- *Honest caveat:* the geometry-locking axis is **power-limited by single-sector collinearity** (the high-el
  dec8 tail has only ~2 aircraft) — so "no directional multipath" is an **honest null, not proof**. A
  reproducible close-range/high-amplitude term exists but is confounded (amplitude vs range vs geometry).

### 5. Observability budget — *why* blind localization is km-scale (NOT a fundamental wall)  ·  **INDEPENDENTLY VERIFIED (certification-null)**
The receiver/direction inverse is **neither fundamentally impossible nor catastrophically ill-conditioned**.
The Fisher information matrix is only **mildly conditioned (κ = 2.63 dec8 / 8.67 dec14)**, with its weak
eigenvector pointing **E–W / along range** to the WSW traffic. The km-scale error is a quantitative budget:
single-sector geometry + within-track correlation (ICC 0.90) collapse **N ≈ 25 000 messages to ≈ 13 effective
independent looks** on the weak axis, and the per-look Fisher curvature sets a **~1 km "beamwidth."** The
chain **error ≈ ℓ·σ/√looks ≈ 0.44–0.48 km** reproduces the empirical 0.74–0.91 km to order of magnitude. A
**synthetic multi-sector geometry with the SAME N restores the looks (16→55) and drives κ→1.4** — proving the
limit is **geometry / effective-sample-size, not a wall**. The verifier reproduced κ via an independent
finite-difference Fisher matrix (never using the analytic gradient).
- *This directly delivers the correction you required:* the km-scale result is an **empirical, geometry-driven
  observability limit**, explicitly **not** a mathematical impossibility — and it names the fix (angular
  diversity), not "more hardware" generically.

## Key mathematical derivations (strongest directions)
- **Thermal coherence baseline:** for a common signal in independent per-channel noise with SNRs ρ₁,ρ₂,
  `γ_th = 1/√((1+1/ρ₁)(1+1/ρ₂))` → |γ|→1 as SNR→∞. The data plateau at 0.010–0.013 where γ_th predicts
  <0.002 ⇒ a real SNR-independent floor (Result 4).
- **Finite-sample independence null:** under true independence the complex correlation magnitude has
  `|ρ|₉₅ ≈ √(3/N)` (MC-validated). Measured 0.18 at N≈16 M ⇒ 150–430× the floor (Result 1).
- **Effective looks / design effect:** with intraclass correlation ICC over per-aircraft clusters of mean
  size m, `ESS ≈ N / (1+(m−1)·ICC)`; ICC 0.90 collapses N→~137 clusters, and single-sector projection onto
  the weak axis leaves ~13 independent looks ⇒ `σ_pos ≈ ℓ·σ_φ/√looks` ≈ 0.5 km (Result 5).
- **Allan variance trend:** a free-running oscillator with frequency drift gives `σ_y(τ) ∝ τ`; observed
  49→196 ppb over 30→240 s matches (Result 3).

## Novelty assessment (honest; no invented citations)
The *techniques* are all established (thermal coherence model, complex coherence/MSC, IQ-image ratio, Allan
deviation, Fisher/CRLB, design-effect/ESS). The **novelty is the application**: using a **cooperative ADS-B
fleet as an ensemble of opportunistic probes to characterize a cheap coherent SDR blind** — its inter-channel
noise independence, coherence floor, passband match, and **oscillator Allan stability** — and an
**observability-budget reframing** of blind self-localization. The most striking, actionable new result is
that a "coherent" dual-channel SDR has only **~15–18 dB inter-channel noise isolation**, which bounds any
downstream coherent gain. A literature review is required before any novelty is claimed publishable; these
are "novel to us / novel application" pending that review.

## Classification summary
| # | Finding | Status |
|---|---------|--------|
| 1 | Inter-channel noise coupling (~15–18 dB isolation) | **verified** (detection); internal-vs-external **preliminary** |
| 2 | Passband <1 dB / IQ-image ≥54 dB certification | **verified** |
| 3 | Fleet recovers ~1.2 ppm LO drift (Allan σ∝τ) | **verified (dec8)**; cross-session **preliminary** |
| 4 | ~1 % SNR-independent coherence floor, white, non-directional | **verified** |
| 5 | Observability budget: km-scale = ESS≈13, κ mild, not a wall | **verified** |
| — | Directional multipath signature | **inconclusive** (collinearity-limited honest null) |
| — | RX3 three-element closure phase | **not tested** (alignment feasibility gate failed) |

## Investment assessment — which directions deserve further work
1. **Inter-channel noise coupling (Result 1) — HIGHEST.** Actionable (bounds beamforming), surprising, and
   has a clean decisive next step (terminated-input bench capture). Likely the most publishable single result.
2. **Observability budget (Result 5) — HIGH.** Turns a year of "localization is hard" into a principled
   ESS/geometry statement and a concrete prescription (angular diversity, not generic hardware). Strong thesis
   framing; cheap to extend with a second-sector recording.
3. **Fleet-as-frequency-reference (Result 3) — HIGH, needs a longer 2nd recording** to make it
   cross-session. Novel application; connects to the computational-sensing systems angle (streaming
   mergeable CFO sketches).
4. **Coherence-floor certification (Result 4) — SOLID, mostly done.** Good as a supporting instrument spec.
5. **Directional multipath / RX3 closure — LOW now.** Both are geometry/hardware-gated; revisit only with
   multi-sector data (multipath) or a proper global RX3 alignment method (closure).

See **HARDWARE_PLAN.md** (ranked experiments by information-per-cost).
Per-finding detail: `FINDINGS_frontend.md` (+`frontendIV`), `FINDINGS_CFO.md` (+`D1verify`),
`FINDINGS_trackfloor.md` (+`_verify`), `FINDINGS_OBS.md` (+`OBSVERIFY`). Reproduce: `exp_*.py` read
`scripts/blindloc/features_rich.json` + raw IQ; deterministic seeds; see PROVENANCE.md.
