# Inter-channel phase offset — within-capture stability (measured) and the across-retune method (ready)

Status 2026-11-04. Built from the single dual-channel capture (`data/capture02.sink`, ~53 s, one
continuous recording at a fixed tune + gain). Script: `scripts/phase_offset.py` (numpy + matplotlib
only, read-only, streams the 10 GB file in bounded chunks). Companion: `PANORAMA.md`.

Every bearing in this project comes from the inter-channel phase `dphi(f) = arg⟨X1·conj(X0)⟩`. On a
coherent multi-channel SDR that phase carries a **hardware offset** set when the synthesizer locks.
It is **not** a universal constant: a **retune re-rolls it** (the PLL re-locks at a new phase) and a
**gain change can shift it**. So any calibration is per-configuration. This note separates what the
single capture can establish (within-capture stability — **measured**) from what needs the reference
injection + multiple captures (the across-retune switch — **method only, not yet a result**).

## What we measured — within-capture stability (REAL, this capture)

For each of the strongest **distinct** stations (≥ 200 kHz apart, so one modulated station's
sub-bands are not double-counted), `dphi(t)` and coherence are tracked across the whole file. Geometry
is fixed over the capture, so any time variation of `dphi` is **hardware drift + that station's
propagation + measurement noise**.

| station (MHz, prov.) | mean coh | total spread (1σ) | meas. noise | real variation |
|---:|---:|---:|---:|---:|
| 97.60 | 1.00 | **2.4°** | 0.8° | 2.3° |
| 97.40 | 0.99 | 2.9° | 1.3° | 2.5° |
| 93.49 | 0.98 | 7.8° | 3.6° | 6.9° |
| 99.49 | 0.95 | 6.4° | 1.5° | 6.2° |
| 91.60 | 0.95 | 9.6° | 4.0° | 8.8° |

- **BOUND (the result):** the cleanest carriers' inter-channel phase stays within **~2.4–2.9° over
  the full 53 s**, with **no jump, step, or ramp**. That is an **upper bound** on how much the offset
  drifts within one tune + gain. It still includes each station's own propagation + noise, so it is a
  bound, **not** a hardware-only figure.
- **No-jump test (a mid-capture retune/gain switch would be a sustained step):** on the cleanest
  carrier, the largest adjacent-point change is **5.0°**, the first-half vs second-half mean differs by
  **+2.0°**, and the end-to-end linear trend is **−0.7°** over the whole capture. Every stable
  station's half-vs-half difference is small (+2.0, +0.4, +6.8, −4.1, −1.1°) → **no retune-like switch
  occurred mid-capture**; the capture is a single continuous tune.

## What we cannot claim — the honest limit

**Hardware offset and per-station propagation cannot be separated from over-the-air signals alone.**
An earlier draft tried to isolate the hardware as the "common-mode" (the drift shared across stations)
and reported ~2.7°. **That interpretation was refuted by the verification below and is retracted.** The
`dphi` on a signal is always hardware + propagation; a clean hardware-only number needs a known common
reference (the advisor's injection). The honest statement is: *within one tune + gain the offset is
stable to within a few degrees, with no jumps; hardware vs propagation is not separable yet.*

## Verification (adversarial — each check could falsify the claim)

Run against the real capture and against synthetic ground truth (`scratch: verify2.py`):

1. **Robustness** — the cross-station common-mode is 2.2–3.4° across every knob (nfft 4096–16384,
   positions 40–160, band 25–90 kHz, coherence gate 0.85–0.95, station separation 200–300 kHz). The
   *number* is stable. ✓ (but see below)
2. **Noise floor** — per-position phase precision (split-half) is ~2.7° per station, i.e. the
   cross-station "drift" sits at the per-station noise+intra-chunk level.
3. **Extraction disagreement** — circular-mean 2.7°, median 2.1°, 1st principal component 4.5°
   explaining only **49%** of the inter-station variance. No single shared mode dominates.
4. **Tracking (decisive)** — the two cleanest stations correlate **0.02 and 0.17** with the
   "common-mode." If it were a shared hardware drift, those clean stations would track it; they do
   not. The "common-mode" is an average dominated by the wandering stations' propagation.
5. **End-to-end synthetic (decisive)** — inject a known 2° common-mode + 8° per-station propagation;
   the extraction recovers **4.4°, not 2°** → it provably inflates per-station propagation into a fake
   shared mode. **FAIL.**

**Conclusion:** checks 3–5 refute "common-mode = hardware offset." Only the **per-carrier upper bound**
(cleanest carrier ~2.4°, no jump) survives — and it is exactly what is reported above.

## The across-retune method (the advisor's direction) — ready, validated on synthetic

The advisor's plan: inject a reference signal into **both** channels to measure phase alignment and how
it switches across retunes/gain. The measurement is clean because a signal injected **identically** into
both channels carries **only** the hardware offset on its inter-channel phase (no geometry):
`offset = arg⟨X1·conj(X0)⟩` at the reference band, per configuration; the difference between configs is
the switch.

- **Validated on synthetic ground truth (`validate`):** inject a known hardware offset per "retune";
  the estimator recovers each to **< 0.1°** and the retune-to-retune jump to **< 0.11°**.
- **`offset` mode** reads this offset off the injected reference band of **≥ 2 real captures** (different
  tunes/gains) and tabulates the switch. It needs the injection + multi-config captures, so it is
  **tooling that is ready, not a result yet**.

`research/figures/phase_offset_plan.png` is the one-figure summary: (A) measured within-capture
stability, (B) the synthetic across-retune recovery.

## Reproduce (numpy-only, read-only, streams the 10 GB file in bounded chunks)

```bash
# Within-capture stability (REAL): per-station table + figure
python scripts/phase_offset.py stability --iq data/capture02.sink \
  --positions 80 --band-khz 50 --n-carriers 10 --min-sep-khz 200 --coh-min 0.9 \
  --out research/figures/phase_offset_stability.png

# One figure for the advisor: measured stability + across-retune method
python scripts/phase_offset.py plan --iq data/capture02.sink \
  --positions 80 --band-khz 50 --n-carriers 10 --min-sep-khz 200 \
  --out research/figures/phase_offset_plan.png

# Across-retune estimator, synthetic ground truth (no data needed)
python scripts/phase_offset.py validate

# Across-retune offset on REAL multi-config captures (needs the injected reference + >=2 files)
python scripts/phase_offset.py offset --iq-list capA.sink capB.sink capC.sink --ref-freq <MHz>
```

Figures: `research/figures/phase_offset_stability.png`, `research/figures/phase_offset_plan.png`.

## Provenance

- **MEASURED (real capture):** within-capture stability, the ~2.4–2.9° bound, the no-jump test.
- **REFUTED / retracted:** "common-mode = hardware offset ~2.7°" (checks 3–5 above).
- **SYNTHETIC (ground truth):** the across-retune estimator recovery (< 0.1°); illustrative only until
  real multi-config captures exist.
- **PROVISIONAL:** fs ~12.53 MHz, center 95.5 MHz, station labels. The phase offset itself is
  **fs-independent** (a per-bin phase), so the degree figures stand regardless of the fs uncertainty.
- Bearings remain **RELATIVE / UNCALIBRATED**; no real-world localization is asserted anywhere here.
