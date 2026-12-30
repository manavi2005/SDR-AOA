# FINDINGS — TRACK OBS: observability budget for the 2-channel receiver/direction inverse (hyp C4)

**Verdict: certification-null (a positive deliverable).** The ADS-B 2-channel receiver inverse is
**neither a fundamental impossibility nor catastrophically ill-conditioned**. The empirical km-scale
error is a *quantitative observability budget*: single-sector geometry + a clustered, collinear
message set collapse N≈25 k messages to **≈13 effective independent looks** on the weakest position
axis, and the per-look Fisher curvature sets a **≈1 km beamwidth** whose weak axis points **E-W /
along range** to the WSW traffic. A multi-sector synthetic with the *same N* restores the looks and
drives the condition number toward 1 — proving the limit is geometry/ESS, not a wall.

Repro: `cd tools/sdr_studio/fresh_campaign && python3 exp_OBS.py && python3 fig_OBS.py`
(deterministic seed 0; reads `../scripts/blindloc/features_rich.json` via `vlib` geometry; **no
localization is re-run**). Scalars cached to `obs_summary.json`; figure `fig_OBS.png`.

---

## 1. Hypothesis & metric (pre-registered before looking at the final number)

Forward model used by the real localizer (`adsb_selfloc.py`, `blindloc/localize.py`):
`φ_pred = K·cos(el)·cos(az−ψ) + offset`, `K = 2πD/λ ≈ 75.4 rad` (D = 3.30 m baseline).
Parameters `θ = (receiver East p_E, North p_N, baseline azimuth ψ, phase offset c)`.

- **H0** (strawman): the inverse is unsolvable in principle.
- **H1** (naive ill-conditioning): the Fisher information matrix (FIM) is *catastrophically*
  ill-conditioned (κ ≫ 1) with a hard near-null; that alone explains km.
- **H2** (our claim): the inverse is mildly conditioned; km error is an **ESS + beamwidth budget**
  of the single-sector geometry.

Metrics, fixed in advance: (i) FIM evaluated at the surveyed receiver (the FIM is a property of the
*true* geometry — using surveyed az/el here is correct, not a leak: we characterise, we do not
estimate); (ii) position observability = **Schur complement** of the 4×4 FIM onto (p_E, p_N) with ψ
and c profiled out; (iii) condition number κ = λ_max/λ_min and the near-null **eigenvector bearing**;
(iv) **per-look beamwidth** ℓ = 1/√λ (where the noise-free coherent resultant falls to 1/√e); (v)
**effective independent looks** as an aircraft-level Kish ESS of each airframe's Fisher contribution
along an axis (not dimensionality-bounded); (vi) the budget identity `error ≈ ℓ·σ/√looks`.

The analytic position gradient `∂φ/∂r = −(K/R)[b̂ − (b̂·û)û]` was validated to ~1 % median vs
finite differences through `vlib.az_el_from` (WGS84); larger relative errors occur only at gradient
zero-crossings (negligible absolute error).

## 2. Strongest conventional baseline (the over-claim to beat)

The textbook interferometric CRLB treats every message as an independent look:
`σ_pos = σ_φ / √(N·λ_min)`. With N = 25 214 and even a pessimistic σ_φ = 100° (the *measured*
residual scatter at truth, dominated by multipath/model error, not thermal), this predicts
**≈11 m** (dec8) / **≈16 m** (dec14). That is the number a naive analyst would publish — and it is
wrong by ~90×, because the looks are neither independent nor directionally diverse.

## 3. Real-data result (leave-aircraft-out weighting; bootstrap over aircraft)

Per-aircraft-balanced weighting (PROVENANCE: the main lever), plausibility-filtered (1–300 km, el ≥ −2°):

| | dec8 | dec14 |
|---|---|---|
| N messages / aircraft | 25 214 / 124 | 5 890 / 61 |
| κ (Schur position block) | **2.63** [LOO 2.37–2.78] | **8.67** |
| near-null bearing (from N) | **75.8°** (boot 72 ± 18°) | **29.7°** (boot 31 ± 10°) |
| per-look beamwidth weak / strong | 0.99 / 0.61 km (boot weak 95 % [0.80, 1.33]) | 0.72 / 0.24 km [0.55, 1.08] |
| within-track ICC → cluster-ESS | 0.90 → 137 | 0.95 → 64 |
| **independent looks, weak axis** | **12.8** | **7.5** |
| residual phase std at truth | 100° | 96° |

**Budget identity** (dec8): `error ≈ ℓ·σ/√looks` = 0.99 km · 1.75 rad / √12.8 ≈ **0.48 km**, same order
as the VERIFIED empirical 0.74–0.91 km; the per-look beamwidth (≈1 km) brackets it directly. The naive
all-N CRLB (11 m) misses by the √(N/ESS) ≈ 44× ESS deficit. **κ is mild (2.6–8.7): H1 is contradicted.**
The weak axis lies in the E..NE quadrant = the **range direction toward the WSW (az ≈ 267°) traffic**,
exactly as the geometry dictates.

## 4. Controls

- **Synthetic positive control** (same N, controlled azimuth diversity, matched clustering):
  multi-sector → weak-axis looks **55/120**, κ **1.44**, isotropic; single-sector (von Mises matched
  to dec8) → weak-axis looks **16**, κ **2.33**, reproducing dec8 *from geometry alone*; two-sector
  (opposed WSW/ENE) → raises weak-axis looks to **28** and moves the starved axis (null bearing 41°,
  κ 5.2) as opposed bearings add range parallax along the sector line.
  The metric correctly reports good observability when geometry is good → **it is not broken**.
  (The upstream `synth_control` phase injector is orthogonal here: it validates the *phase
  measurement*, already VERIFIED; this track is pure geometry and needs no IQ.)
- **Negative control 1 — phase-shuffle:** shuffling `dphi` leaves κ **identical** (2.7567 → 2.7567):
  the FIM is a function of geometry only and cannot be inflated by the phase data. The gauge ψ* *does*
  move (162° → 81°) — phase can pick the nuisance but never manufacture observability.
- **Negative control 2 — aircraft-label shuffle:** ICC collapses 0.90 → 0.08 (cluster-ESS 137 → 1464),
  confirming the ICC is genuine within-track smoothness, not an artifact of the estimator.
- **Robustness:** leave-one-aircraft-out κ median 2.63, range [2.37, 2.78] — no single airframe drives it.

## 5. Cross-session (dec8 vs dec14) — the reproducibility headline

Both sessions (which share ~1 common airframe, `aba30b`) are single-sector WSW and yield the **same
observability verdict**: mild κ (2.6 / 8.7), near-null in the E..NE range quadrant (76° / 30°), and
~0.7–1.0 km beamwidth. The ill-posedness is a **stable property of the deployment geometry**, not of
a particular session, airframe, or noise realisation.

## 6. Collinearity-aware test — the high-elevation dec8 tail (honest partial)

Pre-committed to reporting a null. Elevation diversity is the only within-session lever on the range
null. The el > 20° subset (n = 328, 8 aircraft) sharpens the **strong axis to 68 m** (el > 40°: 59 m)
and pins the weak axis to a clean E-W bearing (89.5°) — but κ *rises* to ≈36 and the **range null
persists**, with far too few aircraft (ESS) to carry a session-wide fix. Honest conclusion:
high-elevation geometry would help, but the available tail is too thin to resolve range.

## 7. Alternative explanations tested / caveats

- *"κ is actually huge once ψ is unknown"* — tested via the Schur complement (ψ profiled out): κ stays
  mild (2.6), so the cross-range↔ψ degeneracy I hypothesised is **broken** by the 52° azimuth spread.
  Reported honestly against my prior.
- *"It's the 12λ phase wrap (aliasing), not conditioning"* — the expected noise-free objective is
  **unimodal within ±6 km** (half-width ≈2 km, no sidelobes > 0.7 once ψ is re-profiled): the 52°
  azimuth diversity de-correlates the wraps across aircraft, so global aliasing is *suppressed* and the
  limit is the single broad mainlobe, not an alias forest. (The absolute phase ambiguity remains an
  independent, separately-documented issue; it is not what sets the km scale here.)
- *Model error vs thermal noise* — the σ that limits peak-finding is the ≈100° residual at truth
  (multipath/model), not the per-burst measurement precision; this is stated and used, not hidden.
- *CRLB is a lower bound* — the plotted ellipse (panel C) sits inside the empirical 0.82 km circle, as
  it must; the empirical estimator (resultant peak, not MLE, on a shallow R0 ≈ 0.3 peak) does somewhat
  worse, which is why the budget-chain 0.48 km and the beamwidth 0.99 km bracket the achieved 0.74–0.91 km.

## 8. Defensible one-line statement

> Despite N ≈ 25 k messages, within-track correlation (ICC ≈ 0.90) and single-sector collinearity
> reduce the inverse to **≈13 effective independent looks** on its weakest axis; the information
> matrix is only **mildly** conditioned (κ ≈ 2.6, dec8; 8.7, dec14) with the ill-conditioned
> eigenvector pointing **E-W / along range** (bearing ≈76° dec8, 30° dec14) toward the WSW traffic.
> The km-scale localization is therefore a conditioning/ESS fact of the deployment geometry —
> reproducible across sessions and removed by multi-sector diversity in synthesis — **not a
> fundamental impossibility.**
