# AGENTS.md — orientation for AI assistants

Coherent two-channel **1090 MHz ADS-B angle-of-arrival**. Sibling of the continuous-FM project in
`../ie497_hls_sdr_aoa`; this one applies inter-antenna-phase AoA to **intermittent aircraft bursts**,
using each aircraft's decoded ADS-B position as truth/calibration. Start with `README.md`, then read
`docs/LOG.md` (the authoritative, dated experiment log) before changing anything.

## Where to work

- `scripts/` — analysis tools (one per experiment family). `adsb_phase.py` and `adsb_geometry.py`
  are the trustworthy core; `adsb_twochan.py` / `adsb_aoa.py` are early probes that default to the
  wrong 8-bit loader (superseded — don't trust their output).
- `docs/LOG.md` — append new findings at the bottom with a dated heading. This file is the memory.
- `data/` — raw captures, **git-ignored**; guard against ever committing them (multi-GB).

## Build / run

- Decode: `dump1090-fa --iformat SC16Q11 --raw --mlat` (binary at `/opt/homebrew/opt/dump1090-fa/bin/dump1090`).
- Python: `numpy`, `pyModeS` (**v2** — `pip install "pyModeS<3"`; the v3 API differs), `matplotlib`.
- Typical run: `python scripts/adsb_geometry.py --rx1 data/<cap>_rx1.dat --rx2 data/<cap>_rx2.dat --offset-s 0 --total-s 600 --chunk-s 60`.
- The 19-min Dec-8 capture does not fit in RAM as complex64; stream it in chunks (or memmap the int16).

## Measurement invariants (protect these)

- **Format is SC16Q11 (signed 16-bit, ±2047) @ 2.4 MSPS** for the coherent pair. Reading it as 8-bit
  scrambles the phase and fakes "no ADS-B" — this mistake was made once and retracted. Anchor the
  format against file-size/duration and a real decoder before concluding anything.
- **`rx1`/`rx2` are clock-shared** (inter-channel lag ≈ 0, LO offset 0). `RX_RTLSDR1` is an
  **independent** dongle (+2 kHz free-running LO) and is **not** phase-coherent with the pair —
  confirmed un-synchronizable in software with these sparse references (see LOG; this is settled).
- Receiver site **41.8825, −87.6441** (confirmed accurate — not an error source).
- Baseline ≈ **12·lambda** (lambda = 0.275 m) → heavy grating-lobe aliasing (~7.5° spacing). Absolute
  bearing needs the ADS-B position (or more elements / a shorter baseline) to resolve the cycle.
- Bearings/phase use a **relative, uncalibrated** inter-channel offset; the self-cal fits it per run.
- The ~74° per-message phase residual is **multipath/fundamental at this large baseline**, not a bug —
  don't "fix" it by tuning; it's characterized in the LOG.

## Honesty discipline (the point of this project)

- Every claim in `docs/LOG.md` carries an honest status: VERIFIED / NEGATIVE / conditional / corrected.
  Several exciting-looking results were **walked back** after held-out validation (RX3 sync, per-aircraft
  Doppler, an anti-spoof overclaim). Keep that standard: validate out-of-sample before calling something
  verified; label simulations as simulations; state what a result is *conditional* on.
- Prefer a clean negative with a reason over an overstated positive.

## Repo hygiene

- Never commit `data/` (raw captures), video, or ad-hoc working notes — code, the log, figures,
  and these two markdown files are the repo.
