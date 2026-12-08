# RF Direction Panorama — the whole FM band as a 2-D direction map (+ how it moves)

Status 2026-11-03. New deliverable built from the existing single dual-channel capture
(`data/capture02.sink`, ~53 s, ~10.7 GB). Two new, self-contained scripts (numpy + matplotlib
only; read-only on the capture; stream the 10 GB file in bounded chunks). Companion docs:
`00_inventory.md`, `findings.md`, `REPORT.md`. Every claim carries provenance; nothing here
asserts real-world localization.

## The idea (what two antennas produce that one cannot)

A single antenna gives the 1-D RF spectrum — *what* frequencies are on the air. The second
coherent channel adds, for free from one capture, the **entire direction axis**: for every
frequency bin, the inter-channel phase gives a relative arrival bearing. Plot
`frequency × bearing × power` and each strong station collapses into its own tight
`(frequency, bearing)` blob. Then stream the *whole* file and watch each station's bearing,
power and coherence evolve in time — a bearing that drifts while power stays flat is **invisible
to a single antenna**.

- `theta(f) = asin( clip( arg(⟨X1·conj(X0)⟩) · c / (2π·f·d), −1, 1 ) )` — angle off broadside.
- rx0 = even complex sample, rx1 = odd (the capture's native interleave); `d = 0.8318 m`.
- The cross-spectrum `X1·conj(X0)` cancels the common FM audio, leaving the inter-channel
  channel phase; averaging over windows drives down noise while preserving the structure.

## Headline results (from the full capture, averaged 6000×8192-FFT over all ~53 s)

- **13 coherent carriers separate into distinct `(frequency, bearing)` blobs**; 12/13 have a
  carrier-core bearing spread < 5° (many 0.1–0.8°). Bearings are mutually distinct and span the
  full under-spaced range.
- **fs-robustness (the rigor result):** the per-bin inter-channel phase is a *raw observable*
  that does **not** depend on the sample rate. The bearing itself depends on fs only weakly — fs
  relabels the absolute frequency `f` that enters `theta`'s denominator — so re-running at fs = 10 vs
  12.53 MHz shifts each carrier's bearing by well under ~1° across the band (sub-degree near center)
  while mainly relabeling the frequency axis: **robust to** the project's single biggest unknown, not
  strictly identical. (`--fs2` prints how the frequency labels move; it reuses the first-fs bearing
  rather than recomputing it, so it illustrates the relabeling, not a re-derivation at the second fs.)
- **Temporal (uses the whole 10 GB file):** strong carriers (WCKL, WLQI) stay **phase-pinned**
  (coherence ≈ 1.0, bearing flat → array/clock are stable), while `~96.0 MHz` (prov. WLKG)
  **deep-fades > 24 dB quasi-periodically with coherence collapsing 1.0 → ~0.4 in lockstep**
  (candidate co-channel beat / fading), and `~90.5` / `~93.8 MHz` **wander 42–44° in bearing at
  near-flat power**. After common-mode referencing to a stable carrier, per-emitter residuals of
  30–54° remain → the drift is **per-emitter / per-path, not one instrument artifact**.
- **Cross-check:** the panorama's early-vs-late split-half `|Δbearing|` is ~0° for the pinned
  carriers and large (10–20°) for exactly the non-stationary ones — the static and temporal
  views agree.

## Honesty (the plot axes say so too)

- **One capture** → the windows are correlated observations of one fixed geometry, **not**
  independent replicates. Split-half agreement is **within-capture repeatability, not accuracy**.
- Bearings are **RELATIVE / UNCALIBRATED** (no compass meaning until receiver GPS + baseline
  azimuth are recorded).
- Absolute frequencies / station IDs are **PROVISIONAL**: fs is pinned to **~12.53 MHz** from the
  19 kHz stereo pilot (documented **5 MHz is REFUTED**) but not independently certified; center
  95.5 MHz assumed. Callsign labels are nearest-FCC matches and provisional.
- Array is **under-spaced** (d/λ ≈ 0.25–0.30): no aliasing, but sin θ is compressed and phase
  noise maps to larger angle error near endfire (the vertical "skirts" in the panorama are the
  honest SNR→precision signature).
- Whether a per-carrier drift's **cause** is propagation vs residual analog drift cannot be fully
  separated from one capture.

## The one-parameter calibration hook (the real payoff)

The panorama is uncalibrated by exactly **one unknown rotation** (the array broadside azimuth).
Once the pending receiver GPS + one confidently-ID'd strong station (or an FCC
`bearing_from_ref_deg`) is available, fit the **single global offset** that best aligns *all*
measured relative bearings to the FCC tower bearings at once (reuse the self-cal in
`navigate_without_gps.py`). One capture then calibrates the whole band. Gate any such claim with
the DoF / permutation-null / leave-one-out diagnostics from the FM-GPS identifiability study so a
calibration is never reported as a bare RMS.

## Reproduce (numpy-only, read-only, streams the 10 GB file in bounded chunks)

```bash
# Static map + per-carrier sidecar CSV (averages 6000 windows spread across the whole file)
python scripts/rf_direction_panorama.py \
  --iq data/capture02.sink --fs 12.53e6 --center 95.5e6 --spacing 0.8318 \
  --nfft 8192 --nwin 6000 --chunks 40 \
  --labels data/chicago_fm_station_metadata_erp.csv \
  --csv-out research/figures/panorama_carriers.csv \
  --out research/figures/rf_direction_panorama.png --fs2 10e6

# Time axis: track a spread of carriers across the whole capture (chains off the sidecar CSV)
python scripts/rf_bearing_tracks.py \
  --iq data/capture02.sink --fs 12.53e6 --center 95.5e6 --spacing 0.8318 --nfft 8192 \
  --positions 60 --win-per-chunk 300 --band-khz 25 \
  --from-csv research/figures/panorama_carriers.csv \
  --freqs 97.7,97.9,100.0,96.0,90.5,93.8 --ref WCKL \
  --out research/figures/rf_bearing_tracks.png
```

Figures: `research/figures/rf_direction_panorama.png`, `research/figures/rf_bearing_tracks.png`.
Each run completes in a few seconds and never loads the whole file into memory.

---

## The limit — one null, and an honest negative (`scripts/spatial_null.py`)

Two coherent antennas place exactly **one** complex null: `y(f) = X1(f) - w*X0(f)` cancels whatever
arrives with a chosen inter-channel transfer (one direction). How deep the notch goes is set by the
band's inter-channel coherence, `depth = -10*log10(1 - |gamma|^2)`. The script has three modes
(`validate` synthetic ground truth, `table` per-station null depth, `track` the headline probe).

**What is solid.**
- `validate` (synthetic, known angles): a steered null cancels its target and an interferer at a
  different angle survives more as they separate; and the hard 2-element ceiling holds — 1 source
  nulls deep, 2 already drop the coherence, 3 cannot be cleaned by one null.
- On real data the null removes a carrier **cleanly when one arrival dominates**: at the ~96.0 MHz
  target, the 36/80 time points with coherence > 0.9 give an ~11 dB median notch (fs-independent).
- **Control:** a pinned strong carrier (~97.9 MHz) nulls to **17 dB median (min 15.6), 0/80
  collapses** across the whole capture — the method works and the target's misbehavior is specific
  to that carrier, not a broken metric.

**The honest negative (verified by an adversarial pass, which overturned the first draft).** At
~51% of time points the ~96.0 MHz carrier's band-aggregate coherence drops below 0.7; the single
null falls to ~0.6 dB and even the richest per-bin weight reaches only ~2.4 dB, so one null cannot
clean the band there. But this is **not** evidence of a hidden emitter or even a resolved second
path, for three measured reasons:
1. The carrier has largely **faded**: during collapse it sits only ~+0.3 dB above the ambient
   multi-station background (vs ~+19 dB when coherent), even though it is still ~+5.7 dB above the
   *thermal* floor. "Above noise, therefore not a fade" does not hold once the right reference is used.
2. Most of the aggregate-coherence drop is **frequency-selective inter-channel phase** across the
   ~180 kHz band, not narrowband spatial decorrelation: the geometry-robust per-bin coherence at
   collapse is ~0.62, not ~0.38.
3. A single **fast time-varying path** (fading / Doppler / a moving scatterer) reproduces the
   deepest collapses as well as two arrivals would; no second in-band carrier or bimodal phase is
   seen. A 2-element array with one null and ~0.15 s integration cannot separate these.

**The defensible takeaway:** a single static null is only as good as the band's directional
stability. On a well-behaved carrier it delivers a deep, stable notch; on this carrier it fails
~half the time because the inter-channel transfer stops being a stable single direction (>=2
arrivals, one moving path, or deep-fade decorrelation — indistinguishable with two elements). That
is a concrete, measured demonstration of the **2-element ceiling** and of why inter-antenna
coherence alone cannot be read as a bearing or an emitter count. The absolute RF identity is
unverified (96.0 MHz is off the FM grid; it may be WLKG 96.1 under a center offset), but the null
physics is per-bin and fs-independent, so the dB depths stand.

```bash
python scripts/spatial_null.py validate                               # synthetic ground truth
python scripts/spatial_null.py table --iq data/capture02.sink          # per-station null depths
python scripts/spatial_null.py track --iq data/capture02.sink \
  --target-freq 96.0 --control-freq 97.9 --positions 80 \
  --out research/figures/rf_spatial_null_wlkg.png                       # the headline probe
```

Figure: `research/figures/rf_spatial_null_wlkg.png`.
