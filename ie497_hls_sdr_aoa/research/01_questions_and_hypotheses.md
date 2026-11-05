# 01 — Questions, hypotheses, and experiment matrix

Falsifiable hypotheses ranked by information gain × feasibility-today. Each names its
primary metric and what would falsify it. "Today" = runnable now on the existing single
capture + simulation, no new hardware.

## Ranked hypotheses

| # | Hypothesis | Primary metric | Falsified if | Runnable today |
|---|---|---|---|---|
| H1 | The capture sample rate is ~15 MHz (not the documented 5 MHz), so the committed station IDs are correct | detected carriers land on the 200 kHz FM raster + 19 kHz stereo-pilot spacing at the true fs | carriers fit 5 MHz (or neither) better | **Yes** (partly — see decision) |
| H2 | Analog inter-antenna coherence is content-dependent (quiet program → worse) | per-time-block corr(modulation energy, MSC) | no positive correlation across stations | **Yes** — already supported (8/12) |
| H3 | Genuine HD/IBOC energy (symmetric sidebands, below host carrier) exists on ≥1 station and correlates ≥ analog | plausible-IBOC count; MSC_HD vs MSC_analog on those | 0 plausible-IBOC stations | **Yes** — currently **falsified** (0/7 plausible; all adjacent-channel leakage) |
| H4 | Inter-antenna coherence predicts bearing *stability* (repeatability), independent of accuracy | θ circular variance vs coherence, grouped by station | no monotone relationship | **Yes** |
| H5 | Higher coherence predicts lower *bearing error* | circular AoA error vs an independent bearing | — | **No** (needs receiver GPS + orientation = ground truth) |
| H6 | A 2-element array cannot localize a 2D source from one geometry; ≥2 well-separated poses can | position error & covariance under simulated geometries | fusion "succeeds" from one pose / identical poses | **Yes** (simulation only) |
| H7 | The real two channels are a true 0.83 m spatial baseline (not a splitter/fixed cable offset) | antenna-swap sign flip, or known-bearing source | swap does not flip the phase sign | **No** (needs a controlled capture) |

## Decision — highest-value next experiment

**H1 (pin the sample rate / confirm station identities) is the P0 root cause** — every
committed CSV, the trusted-station list, and the entire analog-vs-HD comparison rest on
station IDs that are only correct if fs is right, and a 5-vs-15 MHz error mislabels every
station ≈3×.

Reality check from today's attempt (`research/experiments/pin_sample_rate.py` on the
prefix): the 200 kHz-raster fit is **inconclusive** — too few well-separated carriers, and
the fit is biased toward small fs. So H1 cannot be settled from the IQ alone with this
method. **Action:** (a) strengthen the pin with the **19 kHz stereo-pilot** fiducial (a
narrow line at a known offset is fs-diagnostic and immune to the raster small-fs bias) on a
longer average of `capture02.sink`; and in parallel (b) simply **record** fs/center/spacing
in a per-capture sidecar going forward so this is never ambiguous again. Until resolved,
treat all absolute station IDs and frequencies as provisional.

## Secondary, all runnable today (no hardware)
- **H2/H4 (confidence track):** quantify θ repeatability vs coherence with *group-aware*
  (per-station) splits — never shuffle correlated adjacent windows. Deliver abstention /
  selective-risk curves. This is the strongest near-term real-data contribution.
- **H6 (localization simulator):** the bearings-only resection engine
  (`navigate_without_gps.py`) already demonstrates degeneracy (GDOP, parallel bearings). Add
  explicit **SYNTHETIC** Monte-Carlo: error vs angular noise, vs receiver spacing, vs
  geometry, with seeded reproducibility; and the degeneracy acceptance tests (identical poses
  cannot localize).
- **Reproducibility fix:** regenerate a self-consistent artifact set from one recorded CLI.

## Explicitly deferred (need hardware / ground truth)
- H5 (coherence → bearing error) and any absolute AoA-accuracy claim: need recorded receiver
  GPS + antenna orientation to compute true bearings.
- H7 (real spatial baseline / sign): need an antenna-swap capture or a single surveyed source.
- Real source localization of an unknown emitter: needs ≥2 independent receiver poses.
