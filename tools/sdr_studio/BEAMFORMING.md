# Measured per-aircraft beamforming — technical summary

*Local working notes. Everything here is measured from the two coherent two-channel
1090 MHz captures (Dec-8, Dec-14, Chicago, SC16 @ 2.4 MSPS, 3.3 m ≈ 12 λ baseline).*

## What this adds
The Recording Explorer previously drew **geometric** bearing cones (the direction to
each aircraft computed from its decoded ADS-B position, wedge width = the array's
±4.8° resolution at 12 λ). This adds the **measured** 2-channel beamformer response,
computed from the raw inter-channel phase in the IQ — per aircraft, live along each
trajectory — so the two can be compared directly (the question that prompted it:
*are the cones beamforming? No — these are*).

New layer **Measured beam** (toggle) + an inspector **polar beamformer response**
(measured vs theoretical) + per-aircraft **combining gain**, in both 2D and 3D.

## Measurement (from the IQ, not geometry)
For each decoded DF17 message (precise 12 MHz Beast timestamp → sample index
`t·2.4e6`), the two raw bursts `x1`, `x2` are read from `rx1.dat`/`rx2.dat`
(bounded reads, never the whole file) and measured:

- **inter-channel phase** `dphi = arg Σ conj(x1)·x2` over the clean pulse samples
  (matches the stored `meas`); **coherence** `|γ| = |Σ conj(x1)x2| / √(Σ|x1|²·Σ|x2|²)`.
- **per-channel SNR** from a contiguous burst region vs a clear noise region
  (region-based, not a per-sample threshold — see validation);
- **delay-and-sum combining gain** = `10log10(SNR_combined / SNR_best_channel)` for
  the beam steered to the measured phase; plus the **MRC** (SNR-weighted / adaptive)
  bound `10log10((SNR1+SNR2)/best)`.

The **response surface** over azimuth at the aircraft's elevation is the normalized
conventional output `B(az) = ½(1 + |γ|·cos(φ_steer(az,el) − dphi))`, with
`φ_steer(az,el) = 2π·(D/λ)·cos(el)·cos(az − ψ) + offset` from the self-cal. Its peaks
are the **12 λ alias azimuths** — they are *preserved*, shown as the cyan fan (map) and
the peak markers (polar), never collapsed to one cone.

## Assumptions (explicit)
- **Array geometry is self-calibrated against the fleet** (baseline azimuth ψ, offset,
  D = 12 λ fit once over all aircraft's ADS-B directions) — this is position-assisted and
  labeled as such. Each aircraft's **phase is measured independently**; the ADS-B position
  is **never** used to pick the "correct" peak and then re-presented as blind AoA.
- Two coherent elements measure only the phase along one baseline → an **az/el cone**, not
  a unique 3-D direction. Elevation is taken from ADS-B *only to slice* the cone for the
  azimuth plot; it is not independently estimated.
- The response is a normalized conventional beamformer output, **not** a calibrated
  probability distribution.

## Validation
- **Synthetic positive control** (inject a known inter-channel phase, recover with the
  *same* estimator): phase error **2.98° → 0.39°** over SNR 6→20 dB; coherent combining
  recovers **+2.9 dB** (ideal equal-channel = +3.0 dB). Below ~6 dB the burst *detector*
  itself cannot localize the pulse (reported as a floor, not hidden). This control is what
  exposed — and fixed — a per-sample-threshold SNR estimator that had collapsed the gain to
  ~+0.3 dB at high SNR.
- **Real-burst reproduction** (fresh IQ extraction vs the stored `meas` phase):
  Dec-8 median **|Δ| 7.5°**, 76 % within 20° (n=159); Dec-14 **6.9°**, 73 % (n=107).
- **Low-SNR behaviour** (real): per-burst phase scatter grows as coherence drops
  (Dec-8 66°→89° from the highest to the lowest coherence bin) — consistent with the
  known ~80–90° phase floor.

## Results
- **Combining gain is real but modest, and imbalance-limited.** Balanced aircraft
  (|imbalance| < 2 dB): median **+1.3 dB** (Dec-8), **+1.82 dB** (Dec-14); fleet p90
  **+1.65 / +1.89 dB**. `corr(gain, |imbalance|) = −0.92 / −0.94`: the ~5 dB median
  inter-channel amplitude imbalance is what caps equal-weight delay-and-sum. The
  SNR-weighted **MRC** bound recovers more (median +0.96 / +1.54 dB across the whole
  fleet, imbalanced cases included). These p90 figures are consistent with the project's
  banked beamforming results (≈ +17 % / +61 % linear SNR ≈ +0.7 / +2.1 dB).
- **The measured peak rarely sits exactly on the ADS-B bearing** — the per-burst residual
  reflects the ~80–90° RMS phase floor (multipath + 2.4 MSPS + calibration), the same
  reason precise *blind* AoA is not possible with one 12 λ baseline.

## Limitations
- 12 λ aliasing → many indistinguishable azimuths (preserved, not resolved).
- One baseline → no elevation observability; az/el cone only.
- ~80–90° RMS phase floor caps per-burst bearing accuracy.
- Combining gain limited by inter-channel amplitude imbalance and finite coherence.
- Synthetic burst detection floor ≈ 6 dB SNR (real bursts are located via dump1090's
  timestamp, so this does not gate real-data phase).
- Self-cal geometry is position-assisted (fleet-wide, one-time), explicitly labeled.

## Reproduce
```bash
# per-aircraft combining gain + validation + example snapshots -> static/data/beam_<rec>.json
python3 scripts/adsb_beam_response.py --rec dec8 \
    --rx1 <…>_rx1.dat --rx2 <…>_rx2.dat \
    --beast /tmp/dec8_beast.txt --features <…>/features.json
# (Beast dump: dump1090 --ifile <rx1> --iformat SC16Q11 --mlat > /tmp/dec8_beast.txt)
```
Frontend reads the baked per-aircraft `meas` (phase) + `beam_<rec>.json` (gain/examples)
live in the Recording Explorer — toggle **Measured beam**, select any aircraft.

## Lab View — first-person from the receiver
A 4th Explorer source mode (`Lab View`) renders the airspace **from the receiver's own
antenna**, so the measured beamforming is projected directly onto the sky the lab window sees.

- **Camera**: a pinhole at the receiver (Skybridge, ~100 m AGL; adjustable) with interactive
  **look azimuth / elevation / field-of-view** (sliders or drag). A world direction (az,el)
  maps to screen via a rectilinear projection.
- **Skyline**: built from 706 real OSM building footprints ≤ 750 m (`environments/chicago_near_rx.geojson`);
  each building's silhouette elevation = `atan((height − antenna)/range)`. (Near buildings only;
  the distant downtown towers beyond 750 m are not in this set.)
- **Aircraft**: drawn at their decoded az/el; multi-aircraft with click-to-select.
- **Measured beamforming on the sky**: the measured phase is projected as **cyan iso-phase
  arcs** — for every alias `m` of the 12 λ baseline, the locus
  `cos(el)·cos(az−ψ) = (dphi + 360m − offset)/(360·D_λ)`. Every point on an arc shares the
  measured inter-channel phase, so the aircraft could lie anywhere along it: the **ambiguity is
  shown, not resolved**. Yellow dashed = the geometric ADS-B bearing (toggle).
- **Playback-synced** with the recording timeline; the arcs and aircraft evolve together.
- **AR mode**: swaps the synthetic sky for an **approximate-pose frame from the lab-window
  video** (`labview_ar.jpg`) and overlays the same projection — adjust az/FOV to line it up.
  Pose is approximate (not photogrammetrically calibrated).
- **All-sky field**: blends every active aircraft's measured beamformer response into one glowing
  sky (per-cell max over up to ~22 aircraft) — a superposition of per-source responses, not a
  single-snapshot spatial spectrum.
- **Radar pings**: each aircraft flashes an expanding ring at its **real elicited-reply times**
  (`pings_<rec>.json` — DF11/4/5/20/21 timestamps straight from the IQ). The rotating ATC radar
  illuminates each aircraft ~once per turn, so the flashes recur at the measured **13 RPM** — the
  radar-rotation discovery made visible from real data (reply times real; period measured; no faked
  sweep phase).
- **Recorded vs live**: the view always shows a **RECORDED PLAYBACK** banner. A **Live SDR**
  control is present but **disabled and labeled "architecture only — not yet implemented"**;
  the renderer consumes a generic per-frame source (cursor → az/el/phase), which is the hook a
  future live stream would feed, but **no live functionality is claimed or built**.

### Independent math audit (passed)
An independent audit of the measured-phase pipeline (measure() → self-cal fit → predDphiDeg →
Lab-View arcs/field/projection) found **no sign/unit/convention errors**, **no ADS-B→measured-lobe
leakage** (every measured overlay uses only the measured phase; ADS-B draws only the separate
geometric bearing + the residual/separation), and confirmed the **intensity sharpening is
display-only** (the beamformer output B is never modified). Pinhole projection signs verified
(increasing az → right, increasing el → up; square-pixel FOV). One honest clarification it
surfaced: the 2D-map **"12λ aliases" fan is a *geometric* illustration keyed to the reported ADS-B
azimuth** (slider-adjustable baseline, no offset term) — it coincides with the *measured* beam
peaks only at zero residual; the Lab-View arcs, by contrast, use the fitted self-cal params and are
the true measured loci. Negligible note: `D_lam=12` hardcoded vs fitted `D/λ=11.998` → ≤0.6°
systematic, trivial against the ~80° floor.

### Is the sky field "real" beamforming?
Yes — it is the **closed-form conventional (delay-and-sum) beamformer response**
`B(az,el) = ½(1 + |γ|·cos(φ_steer(az,el) − φ_measured))`, driven by the **measured** inter-channel
phase + coherence from the IQ (validated: fresh extraction reproduces stored phase to ~7°; synthetic
phase recovery 0.39°). Honest limits, shown not hidden: two elements on one 12λ baseline resolve only
`cos(el)·cos(az−ψ)`, so the response is a family of alias cones (the glowing bands), not a pencil beam;
magnitude is normalized (shape exact; absolute SNR is the separate measured combining gain); it is
per-decoded-aircraft (its own bursts), not a blind all-sky power scan; geometry calibration is fleet-fit
(position-assisted).

Limitations: rectilinear projection (not the map's exact perspective); near-skyline only;
AR pose approximate; elevation of the beam arcs assumes the self-cal geometry (position-assisted,
fleet-wide). Script path: the Lab View is in `static/js/labs/explorer.js` (mode `labview`);
AR frame `static/data/labview_ar.jpg`.
