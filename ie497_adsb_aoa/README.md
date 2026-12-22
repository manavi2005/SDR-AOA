# ie497_adsb_aoa

Two-channel **coherent 1090 MHz ADS-B angle-of-arrival** — the aircraft-signal sibling of the
continuous-FM work in `../ie497_hls_sdr_aoa`. A low-cost, two-antenna **clock-shared** SDR receiver
measures the inter-antenna phase of every decoded ADS-B burst, and uses each aircraft's own decoded
position (CPR) and known 1090 MHz waveform as truth and calibration. The result is a
**self-calibrating interferometer** built from opportunistic aircraft transmissions, plus a family of
physical-layer signal-processing results (collision separation, weak-signal recovery, anti-spoofing,
a Doppler speed gun, an RF biometric) that a decode-only ADS-B pipeline cannot produce.

## Project Overview

ADS-B (Automatic Dependent Surveillance–Broadcast) is the 1090 MHz signal every airliner transmits:
short pulse-position-modulated bursts carrying the aircraft's identity, position, velocity, and
altitude. A single receiver can *decode* those bursts; two **coherent** receivers can additionally
*measure the direction* each burst arrives from, by comparing the carrier phase between the two
antennas. This project does exactly that on real recordings, and — because each aircraft also *tells
us where it is* — every bearing can be checked against ground truth without any external survey.

Same core relation as the FM project, adapted from a continuous carrier to intermittent bursts:

```
dphi       = arg < X2 · conj(X1) >                                   (per-message inter-antenna phase)
dphi_geom  = (2*pi / lambda) * ( dE·sinAz·cosEl + dN·cosAz·cosEl + dU·sinEl )   (geometric prediction)
```

At 1090 MHz, `lambda = 0.275 m`. The antenna baseline is **~12·lambda**, so the measured phase is
heavily **aliased** — grating lobes land roughly every 7.5° — and the decoded ADS-B position is used
to resolve which cycle a measurement belongs to. That large baseline is a double-edged sword: it is
why absolute bearing is ambiguous *without* ADS-B, and simultaneously why, *once the cycle is
resolved*, the bearing is sub-degree precise (`dphi/dtheta ≈ 75°` of phase per degree of bearing near
broadside).

> **Honesty discipline (the point of this project).** Every result in `docs/LOG.md` carries a status:
> **VERIFIED / NEGATIVE / conditional / simulation / corrected**. Several exciting-looking results
> were **walked back** after held-out validation (software-synced 3rd channel, per-aircraft Doppler,
> an anti-spoof overclaim, a "1382-message" recovery). A clean negative with a reason is preferred to
> an overstated positive. Read `docs/LOG.md` for the full dated record, including every retraction.

## The format retraction (read this first)

An early pass misread the 16-bit captures as 8-bit and concluded **"incoherent / no decodable
ADS-B."** That conclusion is **RETRACTED** — the data decodes cleanly. Reading SC16Q11 (signed
16-bit) as 8-bit interleaves each sample's high/low bytes as fake I/Q, which scrambles the phase and
destroys the pulses. Tells in hindsight: the byte histogram piled at 0/255 was the sign-extension
high bytes of small `int16` values, and `size / 4 / 2.4 MSPS = 288 s` matches the 287 s companion
video (an 8-bit interpretation never divided the duration cleanly). **Lesson, applied everywhere
since: anchor the sample format against an external reference (file-size/duration, a real decoder)
before concluding anything.** Experiments 1/2/2b/2c in the LOG are kept, struck through, as the record
of that mistake.

## Measurement invariants (protect these)

These are settled facts about the rig and the data. Don't "fix" them by tuning.

- **Format is SC16Q11 (signed 16-bit, ±2047) @ 2.4 MSPS** for the coherent pair. (See the retraction
  above.)
- **`rx1` / `rx2` are clock-shared** — inter-channel lag ≈ 0, LO offset 0 Hz. This is the precondition
  for carrier-phase AoA and it holds on every capture.
- **`RX_RTLSDR1` is an independent dongle** (+2 kHz free-running LO, own clock) and is **not**
  phase-coherent with the pair. Software-syncing it was attempted thoroughly and is a **confirmed
  negative** with these sparse references (see the RX3 entries below).
- **Receiver site 41.8825, −87.6441** (Chicago) — confirmed accurate, not an error source.
- **Baseline ≈ 12·lambda** → heavy grating-lobe aliasing (~7.5° spacing). Absolute bearing needs the
  ADS-B position (or more elements / a shorter baseline) to resolve the cycle.
- Phase uses a **relative, uncalibrated** inter-channel offset; the self-cal fits it per run.
- The **~74° per-message phase residual is multipath/fundamental** at this large baseline (low-elevation
  urban multipath + single-message CPR azimuth error amplified ~75×), **not** a bug. It was run to
  ground one variable at a time — drift, position jitter, receiver location, measurement SNR, and
  even/odd-pair global CPR position accuracy were each ruled out.

## Data format

| file | format | notes |
|---|---|---|
| `*_rx1.dat`, `*_rx2.dat` | **SC16Q11** (signed 16-bit I/Q, ±2047) @ **2.4 MSPS** | the **coherent pair** (shared clock, inter-channel lag ≈ 0) |
| `*_RX_RTLSDR1.dat` | UC8 (8-bit) @ 2.4 MSPS | an **independent** 3rd dongle (own LO, +2 kHz offset) — NOT phase-coherent with the pair |
| `*_android.csv` | — | video **frame-timing index**, not GPS |
| `*_android.mp4` | — | 4K phone video (night cityscape; environment/site context, not aircraft truth) |

Decode with `dump1090-fa --iformat SC16Q11 --raw --mlat`; CPR positions via `pyModeS` (**v2**).
Antenna baseline (independent hand measurement): **≈ 4 ft E, 10 ft S** of `rx1`; the self-cal recovers
this and adds a small vertical offset (below). Two sessions are used throughout: **Dec-8** (a ~19-min
capture, the richest — many aircraft, all bearings) and **Dec-14** (with the companion RX3 + video).

## Results (status-tagged — see `docs/LOG.md` for evidence)

| # | Result | Status |
|---|---|---|
| Coherent per-message phase | decode + align + `dphi`, per-message coherence median **0.94** (81% > 0.8) | **VERIFIED** |
| Self-calibrating antenna geometry | baseline solved from aircraft: **≈ +3.9 ft E, −10.3 ft N, +0.6 ft U**, matching the hand measurement to ~0.3 ft and surfacing a small vertical offset the horizontal-only hand model omits; no drift over 10 min | **VERIFIED** |
| Cross-date validation | Dec-8 baseline applied to Dec-14 without refit: horizontal agrees to **~0.1 ft (3 cm)** across 6 days; AoA 1.41° vs 1.37° own-fit | **VERIFIED** (vertical offset soft) |
| Sub-degree AoA | once the cycle is resolved against ADS-B, bearing error **median 0.34°, RMS 1.15°** (n≈2234, 50 aircraft) | **VERIFIED, conditional** (precision validation, not blind DF) |
| Complex-weight collision separation | amplitude+phase spatial null **+16 dB** over phase-only; recovers **1.56×** more collision-masked messages (phase-only +586 → complex +915, of which 329 phase-only misses) | **VERIFIED** |
| 2-channel beamforming recovery | beam `y = z1 − e^{jφ}z2` over a phase scan recovers messages **neither channel decodes** (+61% over the best single channel, real ICAOs) | **VERIFIED** (mostly diversity; true nulling capped ~8 dB) |
| Soft-decoder weak-signal recovery | coherent MRC + LLR-guided CRC repair give **~4.5–5.0 dB** total sensitivity gain (4.51 ± 0.24 dB over 12 seeds); components MRC vs single **+2.3 ± 0.3**, vs diversity **+1.7 ± 0.3**, repair **+2.2 ± 0.3 dB**; false repairs near-zero (worst cell 0.5%) | **VERIFIED** (multi-seed/window) |
| Track-gated repair | aggressive syndrome repair recovers +0.15–0.21 more weak frames than conservative; the ICAO-in-active + position-continuity gate isolates **real sub-threshold recoveries** (frames dump1090 missed) from noise phantoms; residual phantom leak ~1/10⁵ seg | **VERIFIED** (adversarially) |
| Weak-frame recovery (real data) | standalone preamble detector (93% recall) + coherent MRC recovers **196** `flips=0` real DF17 beyond the best 2-channel dump1090 baseline (rx1∪rx2, 2-bit); 181/196 multi-frame; **0 novel aircraft** | **VERIFIED** (fair baseline; earlier "1382 / 14 aircraft" retracted) |
| Physical-layer anti-spoofing | coherence-weighted **von Mises GLRT** (AoA-vs-claimed-track) reaches **AUC 0.97** vs a carrier-calibrated static spoofer; combined (GLRT OR carrier) catches 100% of naive and 92% of calibrated spoofers, 100% of geometrically-identifiable tracks | **VERIFIED (simulation)** |
| Carrier-offset RF fingerprint | 173 aircraft separated by transponder carrier offset (−28…+196 kHz); clear outliers unique, central cluster collides | **VERIFIED** (weak discriminator; AUC 0.865 as a spoof screen) |
| Doppler "speed gun" | per-aircraft radial velocity from the carrier Doppler tracks ADS-B velocity at **r = 0.73–0.91** (11 large-swing aircraft); carrier crosses rest frequency at closest approach | **VERIFIED** (large-swing targets; blind flyby fit degenerate) |
| Transponder RF biometric | aircraft re-identified by carrier-offset fingerprint: temporally stable **r = 0.99**, split-half top-1 re-ID **~44% at 1/68 chance (z = 28)** | **VERIFIED** (single session; ~1-D feature) |
| Equivalent-time pulse shape | 0.5 µs pulse reconstructed on a **~25×** finer grid via pulse repetition (10–90% rise ~372 ns, receiver-bandlimited) | **VERIFIED** (reconstruction, not new bandwidth) |
| Directional multipath / reflector | multipath 2–3× stronger toward **N**; rx2/rx1 amplitude swings **~17 dB** with azimuth (r = −0.86) — an amplitude-only bearing cue, located to ~N and cross-confirmed by two methods | **VERIFIED** (direction only) |
| FM passive-radar chain | on the FM capture: **63.5 dB** direct-path/clutter cancellation, clean range-Doppler — but co-located omnis + no simultaneous ground truth → no confirmed aircraft | **Chain VERIFIED; detection limited** |
| Blind operation (no ADS-B) | 4 approaches to reconstruct trajectory/speed with no ADS-B all fail (path RMSE 40–56 km) — hard wall from 12λ aliasing + collision-corrupted carrier | **NEGATIVE** (needs hardware) |
| Blind bearing (no ADS-B) | wrapped phase + 17 dB amplitude pattern + Viterbi/kinematic fit reaches only 6% within 8° (random 2.8%) — the amplitude cue is too coarse vs the 23-fold grating | **NEGATIVE** (hardware-limited) |
| 3rd-dongle software sync | within-burst coherence **0.81** (RX3 *is* coherent over 120 µs), but the free-running 2 kHz LO cannot be phase-locked across sparse bursts — held-out prediction fails (94–105° ≈ random) | **NEGATIVE** (needs a clock-shared 3rd channel) |
| RX3 as diversity | matched by content, RX3 adds **156 msgs (+0.8%), 0 new aircraft** over rx1∪rx2 — the coherent pair already catches ~everything | **NEGATIVE** (with reason) |
| Temporal SIC / ADS-B passive radar | ideal-waveform subtraction ~0.9 dB; ADS-B's −4.7 dB ambiguity sidelobes make it a poor radar illuminator | **NEGATIVE** (with reasons) |

**Headline takeaway.** The coherent pair gives a robust, **self-calibrating** interferometer and strong
signal-processing results — collision separation, weak-signal recovery, a likelihood-ratio
anti-spoof, a Doppler speed gun, an RF biometric. The limits that remain — **blind** (ADS-B-free)
localization and a **3-element** (elevation) array — are **hardware-limited** at this ~12λ, 2-element,
2.4 MSPS setup. They need a *shorter baseline*, a *clock-shared 3rd channel*, or a *wider-band*
capture — not more processing. That boundary was established by running each idea to a controlled
negative, not by assuming it.

## Folder structure

```
ie497_adsb_aoa/
├── scripts/        # Python analysis tools (one per experiment family) — see "Scripts" below
├── docs/
│   └── LOG.md      # the authoritative, dated experiment log — every result, negative, and correction
├── figures/        # result plots (PNG) referenced throughout the LOG and this README
├── data/           # raw captures (GIT-IGNORED; live on disk only, never in git history)
├── README.md       # this file
├── AGENTS.md       # contributor orientation (layout, invariants, honesty discipline)
└── CLAUDE.md       # points contributors at AGENTS.md / README.md / docs/LOG.md
```

## Setup

Python-only (no compile step); decoding is delegated to `dump1090-fa`.

```bash
# 1. ADS-B decoder (macOS/Homebrew shown; any dump1090-fa / readsb works)
brew install dump1090-fa
#    binary lands at /opt/homebrew/opt/dump1090-fa/bin/dump1090

# 2. Python deps (pyModeS v2 — the v3 API differs and will break CPR decoding)
python -m pip install numpy "pyModeS<3" matplotlib

# 3. Place the raw captures under data/ (git-ignored):
#    data/<timestamp>_rx1.dat  data/<timestamp>_rx2.dat   (the coherent pair)
#    data/<timestamp>_RX_RTLSDR1.dat                       (optional 3rd dongle)
```

Sanity-check a capture before analysis (should print thousands of CRC-valid DF17/18 in 60 s):

```bash
dump1090-fa --ifile data/<cap>_rx1.dat --iformat SC16Q11 --raw --mlat --stats
```

> **Memory note.** The ~19-min Dec-8 capture does **not** fit in RAM as `complex64`. Every tool that
> ingests it streams in bounded chunks (or memmaps the raw `int16`); pass `--chunk-s` / `--total-s`
> rather than loading the whole file.

## Quick start

```bash
# Core: decode + per-aircraft inter-channel (RX2−RX1) phase vs time
python scripts/adsb_phase.py --rx1 data/<cap>_rx1.dat --rx2 data/<cap>_rx2.dat

# Self-calibrated 3-D baseline + measured-vs-geometry overlay (stream 10 min in 60 s chunks)
python scripts/adsb_geometry.py --rx1 data/<cap>_rx1.dat --rx2 data/<cap>_rx2.dat \
  --offset-s 0 --total-s 600 --chunk-s 60

# Whole-pipeline dashboard over every decoded aircraft (the sub-degree-AoA headline)
python scripts/adsb_dashboard.py --rx1 data/<cap>_rx1.dat --rx2 data/<cap>_rx2.dat \
  --offset-s 0 --total-s 240 --chunk-s 60
```

Most tools accept `--offset-s` (start), `--total-s` / `--dur-s` (span), `--chunk-s` (streaming block),
`--coh` (coherence gate), `--figdir figures`, and `--scratch <tmp>` for intermediate decoder output.

## The pipeline, and why each step matters

1. **Decode (`dump1090-fa`, SC16Q11 @ 2.4 MSPS).** Yields ~69 CRC-valid DF17/18 per second — the
   identity, position, velocity, and the 12 MHz message timestamp for every burst. Why: a validated
   decode is the clock and the ground truth for everything downstream.
2. **Per-message preamble re-detection.** dump1090's timestamp lands ~196 samples before the preamble
   with ±88-sample jitter, so each message's preamble is re-found locally. Why: the inter-antenna
   phase must be measured over the *same* high-SNR samples in both channels.
3. **Inter-antenna phase `dphi = arg⟨X2·conj(X1)⟩`** over the message's strong samples, with a
   per-message **coherence** gate. Why: coherence separates clean bursts (median 0.94) from
   collision-corrupted ones; only gated messages feed the geometry fit.
4. **CPR position decode (`pyModeS`).** Turns each aircraft into a known `(az, el, range)`. Why: this
   is the truth the measured phase is compared against and the key that resolves the 12λ cycle.
5. **Geometric phase + self-calibration.** Least-squares fit of the baseline vector `(dE, dN, dU)` and
   a hardware offset to all coherent position messages, unwrapping around the current model and
   iterating. Why: recovers the physical antenna geometry from aircraft alone (a self-calibrating
   interferometer) and exposes the residual's true cause.
6. **Downstream physical-layer analyses.** Collision separation, weak-signal recovery, anti-spoofing,
   Doppler, RF fingerprint/biometric — each built on the coherent raw IQ a decode-only pipeline
   throws away.

## Key findings (with figures)

**1. Per-aircraft inter-channel phase is clean and structured — `adsb_phase.py` (VERIFIED).**
Grouped by ICAO over 60 s: 70 aircraft, 9 with ≥80 coherent messages. Each aircraft's RX2−RX1 phase
vs time shows exactly the expected behaviour — near-constant phase (a fixed bearing), fast sawtooth
wraps (an aircraft crossing bearing quickly), smooth ramps (gradual crossings). Per-message coherence
median **0.94**.

![Per-aircraft RX2−RX1 phase vs time](figures/adsb_peraircraft_phase.png)

**2. A self-calibrating interferometer from opportunistic ADS-B — `adsb_geometry.py` (VERIFIED).**
Fitting the 3-D baseline + hardware offset to 5880 coherent position messages across 95 aircraft
(Dec-8, streamed) recovers **E = +3.7, N = −10.0, U = +0.7 ft** — matching the hand-measured
"4 ft E / 10 ft S" to ~0.3 ft and adding a small vertical offset the horizontal-only hand measurement
omits. The residual-diagnosis panels show the residual is **flat vs time** (no drift; clock-shared
pair confirmed), flat vs elevation, and dominated by per-aircraft azimuth streaks — i.e. single-message
CPR azimuth error amplified by the ~12λ baseline, **not** a geometry-model error. The ~74° residual
survived ruling out drift, jitter, receiver location, SNR, and even/odd-pair global-CPR position
accuracy, one at a time.

![Self-calibrated baseline + residual diagnosis](figures/exp5_selfcal_baseline.png)

**3. Sub-degree AoA, and cross-date reproducibility — `adsb_dashboard.py`, `adsb_crossdate.py`.**
Once the 12λ cycle is resolved against the ADS-B position, the measured bearing matches truth to
**median 0.34°, RMS 1.15°** (n ≈ 2234, 50 aircraft). The large baseline that makes the *phase* residual
look ugly is exactly what delivers sub-degree *bearing*. Freezing the Dec-8 baseline and applying it to
Dec-14 with no geometry refit reproduces the horizontal baseline to **~0.1 ft (3 cm)** across a 6-day
gap and gives essentially identical AoA (1.41° vs 1.37° own-fit) — so the self-cal recovers real,
reproducible hardware geometry, not per-recording overfit. *Honest caveat: the cycle is resolved
**using** the ADS-B position, so this is a precision/consistency validation, not blind direction
finding; the vertical offset differs ~0.6 ft between sessions and should be treated as uncertain.*

![Whole-pipeline dashboard: map, measured-vs-true bearing, fingerprint, error-vs-azimuth](figures/dashboard.png)

**4. Complex-weight collision separation — `adsb_separation.py` (VERIFIED).**
A phase-only (unit-modulus) beamformer cannot null an interferer the two antennas see at *different*
amplitude; the 17 dB azimuth amplitude pattern means the ratio `rho = |x2/x1|` is usually far from 1
(median ~0.39, 77% of bearings > 3 dB imbalance). Matching amplitude **and** phase (`w = h`) turns a
phase-only median null depth of **−3.6 dB** (it actually *amplifies* when `rho ≪ 1`) into **+12.1 dB** —
a **+16 dB** swing. On 15 s of real data this recovers **+915 (1.56×)** collision-masked DF17 vs +586
for phase-only, with 329 that phase-only misses entirely.

![Complex-weight vs phase-only collision separation](figures/collision_separation.png)

**5. Weak-signal recovery — `adsb_softdecode.py`, `adsb_weakframe.py`, `adsb_trackgate.py` (VERIFIED).**
A soft-bit demodulator we control (resample 2.4 → 12 MHz, 4-pulse preamble fine-lock, per-bit half-chip
LLRs; validated to reproduce dump1090 at 95–98% exact-hex on clean bursts) enables a **controlled**
SNR sweep against ground-truth bits — avoiding the trap of counting unverifiable "extra" frames.
Coherent MRC + LLR-guided CRC repair give **~4.5–5.0 dB** total sensitivity gain, robust across windows
and seeds, with false repairs held near zero by restricting flips to low-confidence bits. A standalone
preamble detector (93% recall) + coherent MRC then recovers **196** real `flips=0` DF17 beyond the
fairest 2-channel dump1090 baseline — a modest, real, demod-independent coherence gain (an earlier
"~1382 messages / 14 novel aircraft" was a weak single-channel-baseline artifact and is **retracted**).
Track-gating (ICAO-in-active + leakage-safe position-continuity) makes aggressive syndrome repair safe
and separates real sub-threshold recoveries from noise phantoms.

![Soft-decoder SNR sweep](figures/soft_decode_snr.png)
![Standalone weak-frame recovery vs the fair baseline](figures/weak_frame_recovery.png)

**6. Physical-layer anti-spoofing via a von Mises GLRT — `adsb_integrity.py`, `adsb_fingerprint.py` (VERIFIED, simulation).**
ADS-B has no authentication. Two features a ground spoofer can't fake come out of the coherent IQ: the
**carrier fingerprint** (transponder crystal offset — a *weak* screen, AUC 0.865, catches gross
hardware mismatches only) and **AoA-consistency** (a real aircraft's measured phase tracks its claimed
moving geometry; a fixed ground spoofer radiates one bearing). The decisive statistic is the
coherence-weighted **von Mises generalized likelihood ratio**, not a goodness-of-fit residual — an
earlier wrapped-residual detector scored only ~17% and that was a *detector-design error*, since
corrected. The GLRT reaches **AUC 0.97**; combined with the carrier screen it catches 100% of naive and
92% of carrier-calibrated spoofers, and 100% of the geometrically-identifiable tracks. The residual
blind zone is analytic: near-overhead/radial tracks carry little angular information for either
hypothesis. *Scope: validated against a simulated single static/slow spoofer; a coordinated
multi-transmitter or fast-vehicle spoofer needs the moving-source GLRT variant.*

![Fused integrity monitor: GLRT histogram, ROC, blind zone](figures/integrity_fusion.png)
![Carrier fingerprint + AoA-consistency anti-spoof features](figures/fingerprint_antispoof.png)

**7. A Doppler "speed gun" and a transponder RF biometric — `adsb_doppler.py`, `adsb_reid.py` (VERIFIED).**
Fitting each burst's carrier (coarse ±300 kHz grid → 2 Hz fine) separates a fixed per-transponder
offset from Doppler. For the 11 aircraft with the largest Doppler swing, measured vs ADS-B-predicted
radial velocity correlates at **r = 0.73–0.91**, each carrier crossing its rest frequency exactly at
closest approach. The *fixed* part of that offset is an airframe fingerprint: blind split-half
re-identification gives gallery-vs-probe **r = 0.99** and top-1 re-ID **~44% at 1/68 chance (z = 28)**.
*Honest limits: the speed gun works only for large-swing targets (small-swing aircraft show r ≈ 0),
the fully **blind** flyby fit is degenerate, the biometric is near-1-D (excellent only for the ~13%
with distinctive offsets), and it is single-session repeatability, not cross-day persistence. A
population-level Doppler claim survived; an initial per-aircraft r ≈ 0.92 from 5 hand-picked aircraft
was overstated and corrected.*

![Doppler speed gun vs ADS-B velocity](figures/doppler_speedgun.png)
![Transponder re-identification by carrier-offset fingerprint](figures/transponder_reid.png)

**8. Equivalent-time pulse shape, directional multipath, and the RF-site map — `adsb_distortion.py`.**
The 0.5 µs ADS-B pulse is undersampled at 2.4 MSPS, but it *repeats*, and each message hits a different
sub-sample phase; pooling ~33k aligned pulses reconstructs the pulse on a **~25× finer** grid (rise
~372 ns — the receiver-bandlimited edge, honestly not the true transponder edge). The rx2/rx1 amplitude
ratio swings **~17 dB** with azimuth (r = −0.86), and multipath (1 − coherence) peaks toward **north**,
independently placing a reflector ~N of the antennas by two different methods.

![Equivalent-time pulse-shape reconstruction](figures/exp6_pulse_shape.png)
![RF site map — multipath and amplitude pattern vs azimuth](figures/rf_sitemap.png)

**9. The hardware walls, demonstrated (NEGATIVE, with reasons).**
*Blind bearing* (`adsb_blind_bearing.py`, `adsb_kinematic.py`): resolving the 12λ ambiguity without
ADS-B — wrapped phase + 17 dB amplitude pattern + Viterbi, and a stronger constant-velocity kinematic
fit — reaches only **6% within 8°** (random 2.8%). The amplitude cue localizes to ±30–45° while grating
lobes sit ~7.5° apart, so ~5–6 candidates always survive; breaking the tie needs a 3rd element or a
shorter baseline, not more processing. *3rd channel* (`adsb_rx3_lock.py`, `adsb_rx3_dense.py`): RX3 is
genuinely coherent **within** a burst (median 0.81 over 120 µs), but its free-running 2 kHz LO is too
fast to phase-lock across sparse references — held-out phase prediction is **94–105° ≈ random**, and a
dense all-Mode-S-preamble tracker (15× denser references) confirms the negative from first principles.
*Passive radar*: ADS-B's structured waveform is a poor illuminator (−4.7 dB ambiguity sidelobes); the
FM capture runs the full passive-radar chain (63.5 dB clutter cancellation) but co-located omnis and no
simultaneous ADS-B mean no confirmed aircraft. *Blind trajectory*: four ADS-B-free approaches all fail
(path RMSE 40–56 km).

![Blind bearing / kinematic fit — honest negative](figures/kinematic_bearing.png)
![RX3 operational lock — held-out overfit (negative)](figures/rx3_operational_lock.png)

## Scripts

### Core pipeline
| script | what it does |
|---|---|
| `adsb_phase.py` | decode + per-aircraft inter-channel (RX2−RX1) phase vs time — the core per-message pipeline |
| `adsb_geometry.py` | measured-vs-geometry phase (Exp 4) + self-calibrated 3-D baseline fit (Exp 5), with residual diagnosis |
| `adsb_crossdate.py` | cross-session baseline validation: fit on Dec-8, freeze, apply to Dec-14 without refit |
| `adsb_dashboard.py` | whole-pipeline view over all aircraft — map, measured-vs-true bearing, fingerprint, error-vs-azimuth (the sub-degree-AoA figure) |

### Collision separation & weak-signal recovery
| script | what it does |
|---|---|
| `adsb_separation.py` | complex-weight (amplitude+phase) spatial separation vs phase-only nulling (+16 dB; 1.56× recovery) |
| `adsb_softdecode.py` | soft-bit decoder — coherent MRC + LLR-guided CRC repair on a ground-truth SNR sweep |
| `adsb_weakframe.py` | standalone preamble detector + coherent-MRC `flips=0` recovery, scored vs the fair 2-channel dump1090 baseline |
| `adsb_trackgate.py` | track-gated aggressive syndrome repair — ICAO/position gates split real recoveries from phantoms |
| `adsb_ablation.py` | four-way demod×combining ablation (ground-truthed): is temporal-coherent demod complementary to or redundant with spatial MRC? |
| `adsb_collision.py` | collision ablation: temporal-coherent demod vs spatial nulling vs both, for a weak victim under a stronger interferer (ground-truthed) |
| `adsb_multipass.py` | the full fingerprint → predicted-carrier → masked-detection → spatial-null → coherent-demod recovery pipeline, scored to the strict baseline |
| `adsb_carriertrack.py` | per-aircraft carrier-frequency tracking + leakage-safe held-out prediction (the multipass front-end) |
| `adsb_fpdetect.py` | does a per-aircraft carrier fingerprint improve candidate *detection* beyond a CFAR baseline? (ground-truthed, CFAR-fair) |
| `adsb_gapfill.py` | the dropout-tail probe — interior gaps (an aircraft decoded before *and* after a silence) are the one place recovery adds real information |
| `adsb_sic.py` | iterative temporal successive-interference-cancellation (reconstruct→fit→subtract→re-decode) — controlled **negative** |
| `adsb_sic2chan.py` | decision-directed 2-channel SIC vs the blind-nulling wall (genie-null positive control ~59% at ISR 0) |
| `adsb_mp_sic.py` | does decision-directed SIC-FIR cancellation recover any genuinely-new masked DF17 on the real capture? |

### RF fingerprint, Doppler & biometric
| script | what it does |
|---|---|
| `adsb_distortion.py` | per-aircraft RF signature: carrier offset + equivalent-time pulse-shape reconstruction |
| `adsb_doppler.py` | Doppler "speed gun" — per-aircraft radial velocity from the carrier, validated vs ADS-B |
| `adsb_reid.py` | transponder RF biometric — blind split-half re-identification by carrier-offset fingerprint |

### Integrity / anti-spoofing
| script | what it does |
|---|---|
| `adsb_integrity.py` | unified physical-layer integrity monitor — fuses carrier + AoA-consistency (von Mises GLRT) + amplitude pattern |
| `adsb_fingerprint.py` | the two spoofer-resistant features (carrier fingerprint + AoA-consistency) and their ROC |

### ADS-B-free (blind) direction finding — negatives that diagnose the limit
| script | what it does |
|---|---|
| `adsb_blind_bearing.py` | resolve the 12λ ambiguity without ADS-B: wrapped phase + amplitude pattern + Viterbi continuity |
| `adsb_kinematic.py` | the stronger blind attempt: one integer cycle offset per trajectory under a constant-velocity model |

### 3rd-channel (elevation) feasibility — confirmed negative
| script | what it does |
|---|---|
| `adsb_rx3_lock.py` | operational software phase-lock of the free-running RX3 to the pair, with held-out validation (overfits) |
| `adsb_rx3_dense.py` | dense all-Mode-S-preamble reference tracker — the attempted fix; confirmed negative from first principles |

### Early probes (superseded — kept for the record)
| script | what it does |
|---|---|
| `adsb_twochan.py` | Experiment 1: format / inter-channel lag / coherence first-look (defaults to the old 8-bit loader — see the retraction) |
| `adsb_aoa.py` | Experiment 2: preamble detection + first per-burst phase (same 8-bit-era caveat) |

> `adsb_twochan.py` and `adsb_aoa.py` predate the SC16Q11 correction and default to the wrong 8-bit
> loader; trust `adsb_phase.py` / `adsb_geometry.py` and the LOG instead.

## System limitations

- **Not blind.** Absolute bearing is resolved *using* the ADS-B position; blind cycle resolution at
  12λ / 2 elements / one frequency is a separate, hardware-gated problem (demonstrated negative).
- **No measured elevation.** Elevation is only a *predicted* quantity from each aircraft's 3-D position;
  an independent elevation measurement needs a clock-shared 3rd channel, which this data lacks.
- **~74° per-message phase residual** from low-elevation urban multipath + CPR azimuth error amplified
  by the large baseline — fundamental here, characterized not "fixed".
- **Azimuth coverage gaps** (traffic mostly W/SW toward O'Hare in these windows) weaken any claim that
  depends on bearing diversity.
- **2.4 MSPS undersamples the pulse** (0.5 µs ≈ 2 MHz BW > ±1.2 MHz captured), so fine pulse-shape /
  rise-time distortion is not a usable fingerprint; slow quantities (carrier offset, amplitude,
  coherence) are.
- **RF fingerprint / biometric are near-1-D** and single-session — useful mainly for the minority of
  transponders with distinctive carrier offsets.
- **Anti-spoofing is validated in simulation** against a single static/slow spoofer.

## What would move the walls (future hardware)

- A **shorter antenna baseline** (fewer grating lobes) → blind bearing becomes tractable.
- A **clock-shared 3rd channel** (not a free-running dongle) → elevation + a real 3-element array, and
  it would break the 12λ grating tie for blind operation.
- A **wider-band capture (≥4–5 MSPS)** → true pulse-shape distortion fingerprinting and sharper timing.
- A **purpose-built FM passive-radar geometry** (directional reference + surveillance antennas, with
  simultaneous ADS-B truth) → actual echo detection on the validated FM chain.

## See also

- **`docs/LOG.md`** — the authoritative, dated experiment log: every experiment, every negative, and
  every correction, in order.
- **`AGENTS.md`** — contributor orientation (layout, invariants, honesty discipline).
- **`../ie497_hls_sdr_aoa`** — the continuous-FM / HD-Radio AoA sibling project (C++/HLS + MATLAB +
  FCC-metadata pipeline).
