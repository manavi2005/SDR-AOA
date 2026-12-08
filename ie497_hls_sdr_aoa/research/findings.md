# Findings — SDR AoA research platform

Status as of 2026-10-21. Every claim here is tagged by provenance
(**VERIFIED** from code/data, **REPORTED** from notes, **ASSUMED**, **UNKNOWN**) and by
what evidence supports it. This file deliberately records counterexamples and negative
results, not just averages.

---

## 1. HD vs analog — the earlier headline is an ARTIFACT (corrected)

> **Follow-up:** `HD_GROUND_TRUTH.md` covers the later HD-Radio ground-truth work — the FCC
> facility-ID + ~24 m coordinate match, and a controlled decode negative (nrsc5 cannot lock HD from
> this wideband capture).

**Earlier claim (now retracted):** "of 7 HD-detectable stations, 6 had HD inter-antenna
coherence ≥ analog; WLQI analog ≈ 0.46 vs HD ≈ 0.99."

**Corrected finding (VERIFIED, `scripts/hd_vs_analog.py` with the contamination guard,
`data/capture02.sink`, 400 Welch windows):** the HD advantage was **adjacent-channel
leakage**, not HD. Of the 7 stations with energy in the 129–199 kHz "HD" band,
**0 are plausible IBOC** and **7 are contaminated**:

| station | MSC_HD | up/lo symmetry | HD-band vs own carrier | verdict |
|---|---|---|---|---|
| WLQI 97.6 | 0.99 | 0.01 (one-sided) | **+37 dB** | contaminated (it is WCKL at +201 kHz) |
| WCCQ 98.2 | 1.00 | 0.05 | +32 dB | contaminated |
| WCKL 97.8 | 1.00 | 0.00 | +13 dB | contaminated |
| WTBC-FM 100.2 | 0.91 | 0.02 | +9 dB | contaminated |
| WVAZ 102.6 | 0.80 | 0.15 | +8 dB | contaminated |
| WERV-FM 95.8 | 0.54 | 0.40 | +17 dB | contaminated |
| WIVR 101.6 | 0.56 | 0.44 | +12 dB | contaminated |

**Why it is an artifact.** Genuine HD Radio (IBOC) is a *symmetric dual-sideband* OFDM
signal that sits **~10–20 dB below** its analog host carrier. Every station above shows
the opposite: a **one-sided** sideband that is **stronger than the station's own carrier**
(positive dB). That is impossible for the station's own HD; it is spill from the neighbor
on the adjacent 200 kHz channel (the 129–199 kHz window abuts it). WLQI's "HD" band is
~100% energy from **WCKL at +201 kHz**. The MSC was also power-weighted, so one strong
contaminating region dominated it.

**What the methodology got right (honest negatives):** the coherence *is* a correct
Welch-averaged magnitude-squared coherence over 400 independent segments — the result is
**not** a single-segment / under-averaging artifact, and the analog/HD bands **were**
bandwidth-matched (≈80 bins each). The confounds are spectral contamination and
power-weighting, not averaging or bandwidth.

**Also:** `hd_radio` is UNKNOWN in the metadata for every station, so "HD detected" was only
a spectral-energy test, never verified IBOC decoding.

## 2. What survives — analog correlation is content-dependent

**VERIFIED (same run):** the analog modulation skirts' inter-antenna coherence tracks the
program's modulation energy — **8 of 12 stations** show a positive per-time-block
correlation (quiet program → worse correlation), e.g. WTBC-FM r=+0.91, WCCQ +0.90,
WWDV +1.00, WLQI +0.78. This is consistent with the physical point that analog FM carries
little usable wideband structure when the audio is quiet. It is a *relative* observation on
one capture, not a bearing-accuracy claim.

## 3. The AoA math is correct; accuracy is UNVERIFIABLE on this data

- **VERIFIED:** phase convention `dphi = arg(rx1·conj(rx0))`, `theta = asin(dphi·λ/(2π·d))`
  (angle off broadside) is internally self-consistent across the C++ pipeline, the HLS/CPU
  golden path, and the Python tools. `|x|>1 → NaN` is correct rejection.
- **VERIFIED:** `d = 0.8318 m < λ/2` across the whole FM band (d/λ ≈ 0.25–0.30), so there is
  **no spatial aliasing** — but the array is *under-spaced*, so sin(θ) only spans ±max_phase
  (≈±88–108°) and phase noise maps to a larger angle error than a half-wave array would give.
- **UNKNOWN:** no measured θ has ever been compared to an independently known transmitter
  bearing. The `simulate_aoa → estimate` check recovers the injected angle, but that is a
  *convention/consistency unit test* (same relation injected and inverted), **not** evidence
  of real-world accuracy. Absolute AoA accuracy on real data is UNKNOWN.

## 4. The capture: one session, parameters partly UNKNOWN

- **VERIFIED:** `.sink` is per-sample-interleaved complex64 (rx0 even, rx1 odd). Two
  **coherent, distinct** RX channels (wideband cross-spectrum |ρ|≈0.6–0.74, stable phase —
  rules out a duplicated or independent-tuner channel). `sample.sink` is a **byte-prefix of
  capture02.sink** — there is exactly **one** capture session, so the ~1000 FFT windows are
  correlated observations of one geometry, **not** independent experimental replicates.
- **REPORTED, not VERIFIED:** that the two channels are two antennas on a real 0.8318 m
  baseline. A splitter from one antenna, or two chains with a fixed cable phase offset, would
  look identical in the cross-spectrum. Confirming a real spatial baseline needs an
  antenna-swap capture or a single known-bearing source.
- **Sample rate: documented 5 MHz is REFUTED; true rate ~10–15 MHz but not precisely pinned.**
  Docs/flowgraph/MATLAB say 5 MHz; the committed CSVs imply ~15 MHz (station offsets up to
  ±7 MHz exceed a 5 MHz Nyquist) and even used two *different* centers (98.0 vs 95.5 MHz). Two
  empirical methods were run on the raw IQ: a 200 kHz-raster fit
  (`research/experiments/pin_sample_rate.py`, inconclusive — biased to small fs), and a
  19 kHz stereo-pilot / 19–38–57 kHz-ladder test (`research/experiments/pin_fs_pilot.py`). The
  ladder test ranks **5 MHz lowest** and favors **~10–15 MHz** (8/10 strong stations peak near
  10 MHz, 15 MHz close behind), but no single value is decisive (the FM demod baseband has
  broad energy that confounds a clean pin). **Conclusion: fs ≈ 10–15 MHz, NOT 5 MHz; exact
  value UNKNOWN — must be recorded per-capture.** Because the committed analysis assumed
  ~15 MHz and the true rate may differ, all absolute station IDs/frequencies are provisional.
- **UNKNOWN:** receiver GPS location and antenna baseline azimuth. Without them, θ cannot be
  turned into a compass bearing or validated.

## 5. Reproducibility gaps (must fix before citing any result)

- The committed `output/multistation_aoa_calibrated.csv` is a **stale 31-column** schema
  from an older binary (center 98 MHz, strong Chicago stations); the current code emits 38
  columns; the matching run `output/real_nav_run.csv` (center 95.5 MHz, suburban stations) is
  **git-ignored**; the committed plots come from the stale CSV while `aoa_summary.txt` comes
  from the untracked run. The committed artifacts are **not a self-consistent set**.
- Captures are git-ignored with no checksums, and no run recorded its exact CLI
  (fs/center/spacing/windows), so no headline number is reproducible from a clone today.
- `navigate_without_gps.py`/`hd_vs_analog.py` default `--csv` to the stale CSV, whose missing
  columns make `fix`/`selfcal` silently return "need ≥2 stations".

## 6. Honest bottom line

The signal-characterization, simulation, and bearings-only-resection scaffolding is sound and
(in the code) honestly caveated. But **no statement of absolute AoA accuracy, of HD being
better for bearing, of a "final receiver position," or of real source localization is
supported** by this single, un-ground-truthed, parameter-ambiguous capture. Those claims
should read as *relative / repeatability* statements pending (a) recorded capture metadata,
(b) an independent bearing reference, and (c) more than one spatial observation.
