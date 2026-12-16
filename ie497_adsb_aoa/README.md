# ie497_adsb_aoa

Two-channel **coherent 1090 MHz ADS-B angle-of-arrival** — the aircraft-signal sibling of the
continuous-FM work in `../ie497_hls_sdr_aoa`. A low-cost, two-antenna coherent SDR receiver is
used to measure the inter-antenna phase of each decoded ADS-B burst, using the aircraft's own
decoded position (CPR) and known waveform as truth and calibration.

Core relation (same as the FM project, adapted to intermittent bursts):

```
dphi = arg < X2 · conj(X1) >           (per-message inter-antenna phase)
dphi_geom = (2*pi/lambda) * ( dE·sinAz·cosEl + dN·cosAz·cosEl + dU·sinEl )
```

at 1090 MHz, `lambda = 0.275 m`; the antenna baseline is ~12·lambda, so the phase is heavily
aliased (grating lobes ~7.5° apart) and the decoded ADS-B position is used to resolve the cycle.

## Layout

```
scripts/   Python analysis tools (one per experiment family)
docs/      LOG.md — the running experiment log; read this for the full, dated, honest record
figures/   result plots
data/      raw captures (GIT-IGNORED; live on disk only, never in git history)
```

## Data format (important)

| file | format | notes |
|---|---|---|
| `*_rx1.dat`, `*_rx2.dat` | **SC16Q11** (signed 16-bit I/Q, ±2047) @ **2.4 MSPS** | the **coherent pair** (shared clock, inter-channel lag ≈ 0) |
| `*_RX_RTLSDR1.dat` | UC8 (8-bit) @ 2.4 MSPS | an **independent** 3rd dongle (own LO, +2 kHz offset) — NOT phase-coherent with the pair |
| `*_android.csv` | — | video **frame-timing index**, not GPS |
| `*_android.mp4` | — | 4K phone video (night cityscape; environment/site context, not aircraft truth) |

Decode with `dump1090-fa --iformat SC16Q11 --raw --mlat`; CPR positions via `pyModeS`.
Receiver site (from a reference plot label, confirmed accurate): **41.8825, −87.6441** (Chicago).
Antenna baseline (independent hand measurement): **≈ 4 ft E, 10 ft S** of rx1.

> **Historical note:** an early pass misread the 16-bit captures as 8-bit and wrongly concluded
> "no decodable ADS-B." That is retracted; the data decodes cleanly. Always anchor the sample format
> against an external reference (file-size/duration, a real decoder) before concluding anything.

## Results (status-tagged — see `docs/LOG.md` for evidence)

| # | Result | Status |
|---|---|---|
| Coherent per-message phase | decode + align + `dphi`, per-message coherence median **0.94** | **VERIFIED** |
| Self-calibrating antenna geometry | baseline solved from aircraft: **+3.9 ft E, −10.3 ft N, +0.6 ft U**, matching the hand measurement to ~0.3 ft and surfacing a small vertical offset | **VERIFIED** |
| Cross-date validation | Dec-8 baseline applied to Dec-14 without refit: horizontal agrees to **~0.1 ft (3 cm)** across 6 days | **VERIFIED** (vertical soft) |
| Sub-degree AoA | once the cycle is resolved against ADS-B, bearing error median **0.34°** (n≈2200) | **VERIFIED, conditional** (not blind DF) |
| Complex-weight collision separation | amplitude+phase spatial null **+16 dB** over phase-only; recovers **1.56×** more collision-masked messages | **VERIFIED** |
| Physical-layer anti-spoofing | von Mises GLRT (AoA-vs-claimed-track), **AUC 0.97** vs a carrier-calibrated static spoofer | **VERIFIED (simulation)** |
| Carrier-offset RF fingerprint | 173 aircraft separated by transponder carrier offset | **VERIFIED (weak discriminator)** |
| Equivalent-time pulse shape | 0.5 µs pulse reconstructed on a **~25×** finer grid via pulse repetition | **VERIFIED** (reconstruction, not bandwidth) |
| Directional multipath / reflector | multipath 2–3× stronger toward N; 17 dB azimuth amplitude pattern | **VERIFIED** (direction only) |
| Blind bearing (no ADS-B) | under-determined at 12λ / 2 elements — amplitude cue too coarse vs grating | **NEGATIVE** (hardware-limited) |
| 3rd-dongle software sync | within-burst coherence 0.81, but free-running LO can't be phase-locked across bursts (held-out = random) | **NEGATIVE** (needs clock-shared 3rd channel) |
| Temporal SIC / ADS-B passive radar | ideal-waveform subtraction ~0.9 dB; ADS-B a poor radar illuminator | **NEGATIVE** (with reasons) |
| FM passive-radar chain | 63 dB clutter cancellation, clean range-Doppler — but co-located omnis + no ground truth → no confirmed aircraft | **Chain VERIFIED; detection limited** |

**Headline takeaway:** the coherent pair gives a robust, self-calibrating interferometer and strong
signal-processing results (collision separation, anti-spoofing). Blind localization and a 3-element
(elevation) array are **hardware-limited** at this ~12λ, 2-element setup — they need a *shorter baseline*
or a *clock-shared* 3rd channel, not more processing.

## Scripts

| script | what it does |
|---|---|
| `adsb_phase.py` | decode + per-message inter-antenna phase (the core pipeline) |
| `adsb_geometry.py` | measured-vs-geometry phase + self-calibrated baseline fit |
| `adsb_crossdate.py` | cross-date (fit-one/apply-other) baseline validation |
| `adsb_separation.py` | complex-weight (amplitude+phase) collision separation |
| `adsb_sic.py` | temporal successive-interference-cancellation (controlled negative) |
| `adsb_integrity.py` | von Mises GLRT anti-spoofing + fused integrity monitor |
| `adsb_fingerprint.py` | carrier-offset RF fingerprint + anti-spoof features |
| `adsb_distortion.py` | carrier offset + equivalent-time pulse reconstruction |
| `adsb_blind_bearing.py`, `adsb_kinematic.py` | ADS-B-free bearing attempts (negative; diagnose the limit) |
| `adsb_rx3_lock.py`, `adsb_rx3_dense.py` | 3rd-dongle software-sync attempts (confirmed negative) |
| `adsb_dashboard.py` | whole-pipeline view over all decoded aircraft |
| `adsb_twochan.py`, `adsb_aoa.py` | early format/sync/coherence probes (superseded; see LOG) |

## Run

```sh
# core: decode + per-message inter-antenna phase
python scripts/adsb_phase.py --rx1 data/<cap>_rx1.dat --rx2 data/<cap>_rx2.dat

# self-calibrated baseline + measured-vs-geometry
python scripts/adsb_geometry.py --rx1 data/<cap>_rx1.dat --rx2 data/<cap>_rx2.dat --offset-s 0 --total-s 600 --chunk-s 60
```

Needs `dump1090-fa` on the path and Python packages `numpy`, `pyModeS` (`pip install "pyModeS<3"`), `matplotlib`.

See **`docs/LOG.md`** for the full dated experiment log, including every negative result and correction.
