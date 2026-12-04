# HD Radio as per-station ground truth — a match, and why this capture can't decode it

Status 2026-12-03. Built from the single dual-channel capture (`data/capture02.sink`, ~53 s, one
continuous LimeSDR recording at a fixed tune+gain, center 95.5 MHz). Companion to `PHASE_OFFSET.md`
and `findings.md`. Every claim is tagged by provenance.

## Why HD Radio matters for this project

Every bearing here is **relative / uncalibrated**, and the bearings-vs-FCC-truth test is **null**:
measured bearings do not track true tower directions, because the receiver location/orientation is
unknown **and** station identity is uncertain (the detector snaps each peak to the nearest metadata
channel; it does not verify which transmitter it actually is). **Station identity + a trustworthy
per-transmitter position is the core blocker.**

HD Radio (IBOC / NRSC-5) addresses exactly that: a station's digital sidebands carry a Station
Information Service (SIS) that includes the **FCC facility ID** and the **transmitter coordinates**.
Decoded, that is per-transmission identity + a transmitter-accurate position — the ground truth the
AoA was missing.

## The cross-check — HD self-report vs FCC licensing data (VERIFIED)

An NRSC-5 decode of **WLIT 93.9** reports facility ID **70042** and Station location
**41.8787, −87.6356**. This project's FCC metadata (`data/chicago_fm_station_metadata_erp.csv`) row
for facility **70042** is **WLIT-FM at 41.878917, −87.635611**.

| field | HD self-report | FCC metadata | agreement |
|---|---|---|---|
| FCC facility ID | 70042 | 70042 | exact |
| callsign | LITE / "93.9 Lite FM" | WLIT-FM | same station |
| latitude | 41.8787° | 41.878917° | ~24 m |
| longitude | −87.6356° | −87.635611° | ~1 m |

Separation ≈ **24 m** (a real offset, within a single downtown rooftop — not merely rounding; the
latitude differs in the 4th decimal). This confirms the HD "Station location" field is the **licensed
transmitter site**, not a studio address. Figure: `research/figures/hd_match.png`
(`scripts/hd_match_figure.py`, self-contained, numpy+matplotlib). **Scope:** this compares a reference
HD decode of one station against the FCC database — it does **not** itself decode HD from
`capture02.sink` (see below).

## Decoding HD out of this capture — a controlled NEGATIVE (VERIFIED)

Attempted to decode HD directly from `capture02.sink` with the NRSC-5 decoder
(`scripts/hd_decode_attempt.py` → nrsc5). Two controls frame the result:

- **Positive control:** the nrsc5 binary decodes its own bundled sample (facility ID, Station
  location, MER ≈ +13 dB). The decoder works.
- **Pipeline control:** that known-good sample, upsampled to 12.5 MS/s and run back **down** through
  this project's exact resampler + cu8 packer, still decodes. The extraction is lossless.

With both controls passing, the real capture was swept: the **7 strongest stations** (WBEZ 91.5,
WDCB 90.9, WUSN 99.5, WXRT 93.1, WLIT 93.9, WDRV 97.1, WKQX 101.1) × **both spectral orientations** ×
a **fine fs grid** (12.49–12.57 MHz) × **coherent two-antenna combining** (+3 dB, the one SNR boost
the dual-channel array allows) — ~150 decode attempts. **Zero synchronisation.**

**Conclusion:** the HD digital sidebands sit below nrsc5's acquisition threshold on this **wideband
survey** capture (the digital is ~20–40 dB under the analog, and acquisition is sub-0.1 s so this is
not a clock-drift effect). **SNR-limited, not a tooling issue.** Pulling coordinates end-to-end needs
a **dedicated, higher-gain, single-station** capture.

## IBOC presence check (REPORTED, inconclusive per-station)

`scripts/hd_sideband_check.py` is the IBOC-detection step the metadata asks for (`hd_radio` is
UNKNOWN for all 73 stations). It looks for the characteristic ±129–199 kHz digital plateaus in the
PSD. **Honest limit:** on the dense US FM grid (200 kHz spacing) an adjacent channel's analog skirt
falls exactly in the HD-shoulder region, so a simple shoulder-vs-noise test is contaminated and gives
false positives — consistent with the retraction in `findings.md` §1 (apparent IBOC on this capture
is adjacent-channel leakage). Presence is **not** reliably confirmable from PSD alone; the
decoder-in-the-loop test above is authoritative, and it is negative.

## What this implies for the roadmap

- The single capture is **mined out** for HD; a dedicated higher-gain single-station recording is
  required to decode coordinates and turn HD into usable per-station ground truth.
- Once even a few stations' true positions are decoded, they pin the array broadside offset + handedness
  and let the bearings-vs-truth test (`scripts/aoa` tooling) be re-run against real ground truth.

## Reproduce (read-only; run from the project dir)

```bash
# the match figure (no capture needed)
python scripts/hd_match_figure.py

# IBOC presence check (streams one bounded window of the capture)
python scripts/hd_sideband_check.py

# decode attempt (needs scipy + nrsc5 built separately: github.com/argilo/nrsc5)
python scripts/hd_decode_attempt.py --carrier 91.408 --nrsc5 /path/to/nrsc5
```

## Provenance

- **VERIFIED:** the facility-ID + ~24 m coordinate match (figure); the decode NEGATIVE with its
  positive + pipeline controls (~150 attempts, zero sync).
- **REPORTED / inconclusive:** the PSD IBOC presence check (adjacent-channel-contaminated).
- **PROVISIONAL:** fs ≈ 12.5 MHz, center 95.5 MHz, station labels (unchanged from the rest of the
  project). The decode result does not depend on the exact fs — the grid brackets it.
