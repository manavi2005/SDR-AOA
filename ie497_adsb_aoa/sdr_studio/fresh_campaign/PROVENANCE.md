# Fresh-perspective campaign — data provenance & measurement conventions

Durable, repository-relative foundation for the "inherited-by-a-new-lab" campaign. Everything below is
audited (not assumed). Nothing here is committed/pushed; `tools/` is untracked by standing hold.

## Datasets
| id | role | raw IQ (repo `ie497_adsb_aoa/data/`) | Beast decode |
|----|------|--------------------------------------|--------------|
| **dec8**  | principal | `20261208T211731.461248969_rx1.dat`, `_rx2.dat` (10 GB each) | `dec8_beast_allDF.txt` (127 MB) |
| **dec14** | principal | `20261214T192114.916818175_rx1.dat`, `_rx2.dat` (2.6 GB each) | `dec14_beast_allDF.txt` (41 MB) |
| **dec14 RX3** | 3rd receiver | `..._RX_RTLSDR1.dat` (1.3 GB) | — |
| FM/HD | older, separate | `ie497_hls_sdr_aoa/` | — |

## Hardware / conventions (validate before trusting)
- Coherent **2-channel** SDR, 1090 MHz, **FS = 2.4 MSPS**, SC16 interleaved int16 (I,Q), `/32768`.
- **Antenna baseline UNCERTAIN:** scripts use **D = 3.30 m** (= 12.00 λ, λ = 27.504 cm); baseline note:
  "~3.28 m" (= 11.93 λ). Treat D as an estimated parameter, not a known constant.
- **Phase convention:** `dphi = arg( Σ conj(x1)·x2 )` over the clean high-power pulse samples.
- **Coherence:** `|Σ conj(x1)x2| / sqrt(Σ|x1|² Σ|x2|²)` on the same pulse samples.
- Burst location + SNR/gain use a region-based window (unbiased) vs a ≥200-sample clear noise region.
- Geometry: azimuth from **true North clockwise**, elevation from local horizontal; altitudes are
  **FEET** in the feature table → ×0.3048 for metres. Surveyed receiver (scoring only):
  41.88279, −87.64671, 276 m MSL.
- 3rd RX (RTLSDR) is **independently clocked** — do NOT assume phase coherence with rx1/rx2 without
  demonstrating it. (A prior lock attempt was null.)

## Feature extraction (`scripts/blindloc/regen_features.py` → `scripts/blindloc/features.json`)
Pipeline: Beast ASCII (`@<12-hex 12 MHz timestamp><28-hex msg>;`) → DF17 + CRC-clean → position via
`pyModeS.adsb.position_with_ref(msg, 41.88279, −87.64671)` (surveyed receiver used **only** as the CPR
decode reference; aircraft positions are the legitimate inputs) → timestamp `t = int(hex,16)/12e6` s →
`extract_at(rx1, rx2, t)` (bounded IQ read, window 1400, pad 700) → `measure()` → `dphi, coh`.
Fields per row: `rec, ic, t, lat, lon, alt(ft), dphi(rad), coh`.

### Rich cache (`scripts/blindloc/regen_rich.py` → `scripts/blindloc/features_rich.json`, 32 835 rows)
Same pipeline, richer per-message observables for the execution phase (16 MB):
`rec, ic, t, tc, lat, lon, alt(ft), az, el, rng_km` (az/el/range precomputed from the surveyed
receiver, feet→m — convenience only; experiments that estimate geometry must recompute from a
candidate), plus from `measure()`: `dphi, coh, snr1_db, snr2_db, imbalance_db, gain_db` (delay-and-sum
combining gain), `mrc_gain_db` (maximal-ratio bound), `snr_comb_db`, and `cf` = residual carrier/LO
offset in Hz (phase-slope over the pulse 'on' samples; = LO offset + Doppler, e.g. ~+95 kHz observed).
Validated on a 30-burst smoke test before the full pass. Reproduce: `python3 regen_rich.py`.

### Audited counts & eligibility (regenerated after the old temp cache was auto-deleted)
| rec | DF17 CRC-clean | positioned | **with-IQ-phase (rows)** | uniq ICAO | span | per-ac msgs (med) |
|-----|---------------:|-----------:|-------------------------:|----------:|-----:|------------------:|
| dec8 | 108 109 | 32 735 | **26 708** | 133 | 1171 s | 123 |
| dec14 | 23 991 | 7 587 | **6 127** | 61 | 288 s | 67 |

- **Per-burst coherence is HIGH** (median 0.96; 95 % ≥ 0.5) — the *instrument* is coherent. The low
  "coherence" (0.2–0.46) reported in the localization campaign was the **across-message objective
  resultant**, a different quantity. Keep these distinct.
- Traffic is **single-sector WSW** (az 200–327° dec8, 210–307° dec14), **low elevation** (1–9°),
  **low altitude** (median ~7–10k ft — approach corridors, not cruise), median slant range ~40 km.
- `dphi` is ~uniform (std ~98–109°) — consistent with the 12 λ wrap ambiguity.
- **CAVEAT — occasional CPR mis-decodes:** lat/lon bbox is implausibly wide (dec8 lon −91.8..−83.5);
  a few positions are bad fixes. Eligibility for any geometry experiment should filter implausible
  range/altitude; report how many are dropped.
- **CAVEAT — `position_with_ref`** yields every positioned message (not just even/odd CPR pairs), so
  counts exceed the older even/odd cache; 0 % are <50 ms near-duplicates.

## Reproduction
```
cd tools/sdr_studio/scripts/blindloc
python3 regen_features.py          # rebuild features.json from Beast + raw IQ (minutes)
FEATURES_JSON=$PWD/features.json python3 claim3b.py 6 50   # blind-localization verification
```
Deterministic seeds set in each script. `vlib.py` loads `FEATURES_JSON` env var else the repo-relative
`features.json`. **Do not depend on scratch/temp directories for durable results.**

## Carried-forward VERIFIED findings (use these, not optimistic headlines)
Blind receiver localization median ~0.74/0.91 km (11/12 splits <1.2 km, 1 failure) — an **empirical**
result under tested conditions, **not** a proven floor; balanced per-aircraft weighting is the main
lever; semiparametric nuisance absorbs in-sample / sharpens held-out only; "310–323 m" not stable;
dynamic phase-rate r≈0.17 [0.12,0.24] (not 0.54; dt-confound); cross-session amplitude r≈0.49
[0.30,0.74]; amplitude-vs-phase cell corr 0.42 vs 0.11 (Δ+0.32 CI [−0.09,+0.75], suggestive); common-
gauge calibration does **not** restore cross-session phase predictability; group delay uninformative
(tested estimators); absolute phase ambiguity unresolved; meter-scale not demonstrated. No established
physical mechanism (multipath/drift) — consistency ≠ proof.
