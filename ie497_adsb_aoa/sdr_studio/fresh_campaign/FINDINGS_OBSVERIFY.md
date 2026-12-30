# FINDINGS — INDEPENDENT verification of TRACK OBS (observability budget, hyp C4)

**Verdict: CONFIRMED.** An independent from-scratch reimplementation reproduces every headline number
of the prior agent's observability-budget claim, including via a *different* FIM construction
(finite-difference of the WGS84 phase model instead of the analytic far-field gradient). The adversarial
stress tests (weighting choice, sector restriction, profiling choice, independent ESS definition) do not
contradict the claim — they strengthen it. Two honesty caveats below are worth carrying forward.

Repro: `cd tools/sdr_studio/fresh_campaign && python3 exp_OBSVERIFY.py && python3 fig_OBSVERIFY.py`
(deterministic seed 0; reads `../scripts/blindloc/features_rich.json`; **no localization re-run**).
Scalars → `obsverify_summary.json`; figure → `fig_OBSVERIFY.png`.

---

## 1. What I checked and how it differs from the original

The core claim (hyp C4) has five legs; I reimplemented each independently rather than re-running
`exp_OBS.py`:

| Leg | My independent method (differs from original) |
|---|---|
| (A) FIM is **mildly** conditioned (κ not catastrophic) | FIM built by **central finite-difference** of the real phase model `g=K·cos(el)·cos(az−ψ)` — move the receiver ±1 m in E/N through my own ECEF→ENU az/el and differentiate. Never uses the prior's analytic `−(K/R)[b̂−(b̂·û)û]`. |
| (B) weak eigenvector points E-W / along range | eigenvector of my FD Schur position block |
| (C) ESS collapse to ~13 weak-axis looks | my own participation-ratio ESS over aircraft of nuisance-orthogonalised weak-axis Fisher info |
| (D) budget `ℓ·σ/√looks` ≈ empirical | recomputed from my FD beamwidth, my residual σ, my ESS |
| (E) controls + synthetic | reran phase-shuffle, label-shuffle, multi/single/two-sector synth |

Geometry sanity: my ECEF→ENU az/el matches `vlib.az_el_from` to **0.0 deg** (bit-identical). My FD
Jacobian matches the prior's analytic gradient to **1.3 % median rel. error, correlation 0.99999** —
so the analytic gradient algebra in `exp_OBS.py` is correct.

## 2. Reproduced numbers (finite-difference FIM, per-aircraft-balanced weighting)

| quantity | prior agent | my independent check | match |
|---|---|---|---|
| κ (pos Schur) dec8 | 2.63 | **2.62** | ✓ |
| κ (pos Schur) dec14 | 8.67 | **8.70** | ✓ |
| near-null bearing dec8 / dec14 | 75.8° / 29.7° | **75.8° / 29.7°** | ✓ |
| beamwidth weak/strong dec8 | 0.99 / 0.61 km | **0.99 / 0.61 km** | ✓ |
| beamwidth weak/strong dec14 | 0.72 / 0.24 km | **0.72 / 0.24 km** | ✓ |
| within-track ICC dec8 / dec14 | 0.90 / 0.95 | **0.90 / 0.95** | ✓ |
| weak-axis ESS dec8 / dec14 | 12.8 / 7.5 | **12.9 / 7.5** | ✓ |
| residual σ at truth dec8 / dec14 | 100° / 96° | **100° / 96°** | ✓ |
| budget err dec8 / dec14 | 0.48 / 0.44 km | **0.48 / 0.44 km** | ✓ |
| naive √N CRLB dec8 / dec14 | 11 / 16 m | **11 / 16 m** | ✓ |
| LOO κ dec8 (median[min,max]) | 2.63 [2.37,2.78] | **2.62 [2.36,2.77]** | ✓ |
| synth κ multi/single/two | 1.44 / 2.33 / 5.17 | **1.45 / 2.34 / 5.18** | ✓ |
| synth ESS_weak multi/single/two | 55 / 16 / 28 | **55 / 16 / 28** | ✓ |

The headline is reproduced to the last significant figure the original reported. **H1 (catastrophic
ill-conditioning) is independently contradicted; H0 (fundamental impossibility) is independently
rejected; the ESS+beamwidth budget (H2) holds.**

## 3. Adversarial stress tests (new — not in the original)

1. **Weighting fragility.** κ(dec8) = 2.88 (unit) / 2.89 (coh) / 2.62 (acbal) — **mild under every
   weighting.** The near-null *bearing* does move (48.9° → 75.8°), confirming the prior's own caveat that
   only "E..NE = range quadrant" is robust, not a precise angle.
2. **Profiling choice.** Position-block κ with ψ,c **not** profiled = 3.53 vs profiled Schur 2.62 — the
   mildness is **not** an artifact of the Schur complement. Full 4×4 column-normalised κ = 6.5 (dec8) /
   12.5 (dec14): still mild, not catastrophic.
3. **Sector restriction (the key adversarial test).** PROVENANCE warns of CPR mis-decodes giving a
   sparse wide-azimuth tail (~12 % of aircraft lie outside the WSW sector). If the mild κ relied on those
   possibly-spurious off-sector points, dropping them should blow κ up. It does the **opposite**:
   restricting to az ∈ [180°,330°] gives κ = **1.92** (dec8, from 2.62) and **6.31** (dec14, from 8.70).
   The mild conditioning **survives and improves** under the adversarial cut — it is a property of the
   genuine WSW geometry, not of outlier/mis-decoded points.
4. **Independent ESS.** My participation-ratio ESS (12.9) matches theirs (12.8); the "collapse to ~13"
   is robust to a reasonable alternative definition, not an artifact of one estimator.

## 4. Controls — one is genuine, one is tautological (honesty flag)

- **Aircraft-label shuffle (genuine):** ICC collapses 0.901 → 0.080 — reproduced. This is an informative
  null: it shows the ICC measures real within-track smoothness.
- **Phase-shuffle (tautological):** κ is byte-identical under phase shuffling (2.7489 → 2.7489). This is
  **guaranteed by construction** — the FIM is a pure function of geometry and never ingests `dphi` — so it
  is a consistency check, **not** evidence. The prior agent *did* label this honestly ("FIM is a function
  of geometry only"), but it should not be counted as a substantive negative control. The gauge ψ* does
  move (162° → 81°), confirming phase only picks the nuisance.

## 5. Cross-session reproducibility (the hardware-vs-airframe headline)

dec8 and dec14 (sharing ~1 common airframe) both give the same verdict under my independent pipeline:
mild κ (2.6 / 8.7), near-null in the E..NE range quadrant (76° / 30°), ~0.7–1.0 km weak-axis beamwidth,
ESS collapse to ~8–13 weak-axis looks. The ill-posedness is a **stable property of the deployment
geometry**, reproduced across sessions and across two independent implementations.

## 6. Honest caveats (carried forward, independently confirmed)

- **κ came out MILD (2.6–8.7)**, contradicting the "condition number is huge" framing in the C4
  hypothesis prompt. The principled limit is ESS collapse + ~1 km per-look beamwidth, **not** catastrophic
  linear degeneracy. (This is a correction the prior agent already made; I confirm it.)
- **The budget is an order-of-magnitude bracket, not a fit.** `ℓ·σ/√ESS` = 0.44–0.48 km sits **~1.5–2×
  below** the empirical VERIFIED 0.74–0.91 km; the per-look beamwidth (~1 km) brackets it from above. The
  residual gap is the shallow-peak (resultant ≈0.3) non-MLE estimator. "Same order," as claimed — not an
  exact reproduction of the empirical number.
- **The √ESS "independent looks" step is a heuristic**, not a derived CRLB. ESS_weak itself is robust
  (two definitions agree at ~13), but combining it with the normalised-FIM beamwidth as `ℓ·σ/√ESS` is a
  budget heuristic that happens to land within 2×. I confirm the arithmetic; I flag the interpretation.
- **"Single-sector" is loose:** the dominant arc is ~150° wide (az 180–330°), which already carries real
  cross-range diversity — that is *why* κ is only mild rather than catastrophic. The degeneracy is "half
  the sky missing + range weakly constrained," not a pencil beam.
- **Collinearity is real** (SNR/range/el/az confounded); the high-el dec8 tail (8 aircraft, 328 msgs) is
  too thin to break the range null, as the prior reported. Not re-litigated here.
- The FIM is the **local linearised** observability at truth; the global absolute-phase (12 λ wrap)
  ambiguity is a separate, independently-documented issue and is not what sets the km scale here.

## 7. One-line verdict

> Independently reproduced to the reported precision, including via a finite-difference FIM: the
> 2-channel receiver inverse is **mildly conditioned (κ 2.6 / 8.7)**, its weak axis points along range to
> the WSW traffic, and the km-scale error is an **ESS (~13 weak-axis looks) + ~1 km beamwidth budget** of
> the single-sector geometry — **reproducible and robust to adversarial sector/weighting/profiling cuts**,
> not a fundamental wall. Caveats: the phase-shuffle control is tautological, and the √ESS budget brackets
> the empirical error to ~2× (same order), it does not fit it.
