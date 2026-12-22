# Experiment log — ie497_adsb_aoa

Running record of what each step actually established. Newest at the bottom.

> **!! FORMAT CORRECTION (2026-12-16):** The captures are **SC16Q11 (signed 16-bit, +/-2047), 2.4 MSPS** -- NOT 8-bit. Experiments 1, 2, 2b, 2c below were run on the data misread as 8-bit and their conclusions ("incoherent / no decodable ADS-B") are **RETRACTED**. See "CORRECTION + Experiment 3" at the bottom.

---

## Experiment 1: format, sync, coherence (`scripts/adsb_twochan.py`)

**Goal:** confirm the two channels are a usable coherent pair, and nail the file format, before any AoA.

**Findings (all verified on `rx1.dat`/`rx2.dat`, offset 60 M, 6 M samples):**
1. **Format = `cs8`** (signed 8-bit interleaved I/Q), NOT RTL-native `cu8`.
   - Byte histogram piled symmetrically around the signed zero-crossing (0/255/1/254/...), decaying outward.
   - Read as `cu8` it looked like "100% clipping" (a ~127-count DC offset) — that was a *reading* bug, not bad data.
   - Read as `cs8`: healthy **-11 dBFS**, **<0.5% near-clip**. Capture is fine, not overdriven.
   - `RX_RTLSDR1.dat` is genuinely `cu8` (mean ~127, quiet, std ~8) — a different receiver, not part of the pair.
2. **The pair is COHERENT.** Welch coherence over 91 windows: **max |gamma| = 0.89**, 45 bins > 0.5,
   with the rest of the band at the ~0.10 incoherent-noise floor (noise is uncorrelated, real signals are correlated — exactly as it should be). This is the precondition for AoA.
3. **Already time-aligned.** Inter-channel lag ~= -1 sample (sharp cross-correlation peak, peak/mean ~66),
   so the "sync" start-offset is essentially zero on this capture.

**Open items carried forward:**
- Sample rate still unpinned (file doesn't cleanly divide the 287 s video; no metadata shipped). Pin it from the ADS-B preamble pulse timing (0/1.0/3.5/4.5 us).
- The coherence above is on *continuous* in-band signals; ADS-B AoA is *per-burst* (pulsed) — that's Experiment 2.
- DC spike at band-center (|gamma|~0.35 bin) is the usual RTL DC offset — notch/ignore for AoA.

**Repro:**
```sh
python scripts/adsb_twochan.py --rx1 data/20261214T192114.916818175_rx1.dat \
  --rx2 data/20261214T192114.916818175_rx2.dat --format cs8 --n 6000000 --offset 60000000
```

---

## Experiment 2: preamble detection + per-burst phase (`scripts/adsb_aoa.py`)

**Goal:** detect ADS-B preambles, pin fs, and measure the per-burst inter-channel phase (AoA).

**Finding (important, and not the hoped-for one): on THIS capture (`rx1`/`rx2`, 20261214...), the strong aircraft-band bursts are NOT inter-channel coherent, so straightforward phase-AoA does not work here as-is.** Evidence (rx1/rx2, offset 60 M):
- **No LO frequency offset:** `rx2*conj(rx1)` product spectrum peaks hard at DC (dF ~= 0, peak/median ~2700) -> the pair IS clock-shared (good), so the incoherence is NOT a fixable frequency ramp.
- **Strong events are per-receiver, not common:** only **1%** of rx1's strongest samples are also strong in rx2 at the same index; envelope cross-correlation only ~0.16.
- **No stable bearing:** inter-channel phase at the 30k strongest samples has **std ~125 deg** (near-uniform).
- **Even co-occurring strong bursts** (both channels hot at once) are incoherent (coh median 0.14-0.20; ~1% above 0.8).
- **Duty cycle ~4%** of strong activity per channel -- far too busy for sparse clean 1090 ADS-B (expect <<1%). The band is dominated by dense, strong, incoherent activity.
- The ONLY coherent component is the weak continuous background (the ~44 bins from Exp 1, |gamma|~0.88) -- likely a common CW reference/spur, not aircraft.

**Interpretation (hypotheses, NOT confirmed):** strong per-receiver interference (USB / switching / the 4K-video-capture hardware / local noise) swamping both dongles independently, and/or rx1/rx2 are not a close-spaced phased pair seeing a common aircraft wavefront. It's still possible that weak *coherent* ADS-B sits under the interference, but recovering it would need interference mitigation + a coherence-gated matched detector, and is not guaranteed.

**Next steps:**
- Try the dedicated **Dec-8 two-channel** capture (`...two_channel...tar.gz`) -- may be a cleaner pair.
- Clarify the rig: are rx1/rx2 a close-spaced interferometer on one array, or spatially separated receivers? baseline? is the coherent CW an intentional reference tone?
- Check `RX_RTLSDR1.dat` and whether a 3-RX combination differs.
- Confirm the center is cleanly 1090 MHz and the gain isn't amplifying local noise.

Figure: `figures/exp2_diagnosis.png`.
Caveat: `adsb_aoa.py`'s MAD preamble detector fires on the dense incoherent activity (not just real preambles); it needs a coherence gate + strict pulse-gap test before its rate scan / counts mean anything.

---

## Experiment 2b: the Dec-8 dedicated two-channel capture (same tests)

Peeked 80 MB prefixes of both channels from `...two_channel...tar.gz` (members `rx1.dat`, `rx2.dat`, **11.2 GB each, cs8**).

**Same failure mode as Dec-14 -> the two-channel setup is systematic, not a one-off:**
- inter-channel phase std @30k strong samples = **125 deg** (random); frac rx1-strong also rx2-strong = **1%**; co-occurring-burst coh median **0.19** (only 2% above 0.8, and even those have dphi std 111 deg = noise); welch coherence max 0.88 / median 0.10 / 80 bins>0.5 (weak CW background only).
- **No ADS-B preamble structure:** strict 4-pulse / 6-gap test over the strongest 0.5% of samples gives ~0 hits at every candidate rate (2 / 2.4 / 4 / 8 / 12 / 20 MSPS).
- Spectrum nearly flat (90-10 pct spread 2.2 dB) with one narrow peak 16.6 dB up -> the strong ~2-4%-duty activity is broadband noise-like, not sparse pulses or narrowband carriers.

**Conclusion:** neither two-channel capture yields coherent ADS-B. The strong activity looks like **broadband per-receiver interference**; the only coherent component is a weak common CW (likely a reference tone). This is a capture-quality / hardware-sync / tuning issue, not something post-processing fixes.

**Decisive next check:** run a real ADS-B decoder (dump1090 / readsb, `--ifile`) on one channel -- decodes aircraft => ADS-B is present and the problem is detection+sync; decodes nothing => the captures don't contain decodable ADS-B (tuning / interference). In parallel, clarify the rig (capture-setup questions: how the two dongles are sync'd, is there an injected reference tone + how to apply it, antenna geometry/baseline, exact center freq, gain/AGC).
(80 MB peek prefixes were analyzed then deleted; `data/_peek/` removed.)

---

## Experiment 2c: decoder confirmation (dump1090-fa)

Installed `dump1090-fa` 11.1 and decoded a 50 s chunk of Dec-14 `rx1` (cs8 -> uc8), at 2.4 MSPS AND resampled from every candidate rate (2.0 / 2.4 / 2.56 / 3.2 / 4.0 / 8.0 / 12.0 / 20.0 MSPS -> 2.4):
- **good-CRC messages = 0 at EVERY rate** (1-bit "repairs" 0-3, consistent with random chance on noise; 2-bit 0).
- ~1.5 M Mode-S preamble triggers but none validate -> the demodulator is firing on interference.
- 0 airborne/surface position messages; 0 messages above -3 dBFS.

**DEFINITIVE: the capture contains no decodable ADS-B.** A normal 1090 MHz environment yields thousands of CRC-valid messages in 50 s; this yields zero at any rate. Combined with Exp 2 / 2b (incoherent bursts, no preamble structure, flat interference-filled band), the captures are **interference / noise, not aircraft** -- a capture-setup problem (tuning / interference / gain / antenna), not a post-processing one.

Tooling is now ready to vet the NEXT capture in minutes: `adsb_twochan.py` (format+sync+coherence), `adsb_aoa.py` (preamble/phase), and the `dump1090 --ifile` pipeline (cs8->uc8, rate sweep). Decoder: `/opt/homebrew/opt/dump1090-fa/bin/dump1090`.


---

## CORRECTION (format) + Experiment 3: per-aircraft RX2-RX1 phase WORKS

**RETRACTION:** Experiments 1 / 2 / 2b / 2c are INVALID -- they were run on the data read as 8-bit. The captures are **SC16Q11 (signed 16-bit, +/-2047), 2.4 MSPS, 1090 MHz**. Reading 16-bit as 8-bit interleaves each sample's high/low bytes as fake I/Q, scrambling phase and destroying the pulses -- hence the bogus "incoherent / no ADS-B" result. Tells in hindsight: the byte histogram piled at 0/255 was the sign-extension high bytes of small int16 values; and `size/4/2.4MSPS = 288 s` matches the 287 s video (8-bit never divided cleanly).

**Confirmed with the correct format (SC16Q11):**
- dump1090-fa decodes **reliable ADS-B**: ~4100 CRC-valid DF17/18 messages in 60 s (~69/s), real airborne + surface positions.
- Envelope sparse (~0.5% duty); pair coherent on bursts (co-occurring-burst coh median 0.99).
- `scripts/adsb_phase.py`: decode RX1 with dump1090 (`--raw --mlat`), map 12 MHz timestamp -> sample index (/5), locally re-detect each preamble (dump1090 ts is ~-196 samples before the preamble, +/-88 jitter -> per-message search), measure dphi = arg<RX2 conj RX1> over the message's high-SNR samples. **Per-message coherence median 0.94 (81% > 0.8).**
- Grouped by ICAO: 70 aircraft in 60 s; 9 with >= 80 coherent messages. **Per-aircraft RX2-RX1 phase vs time shows clean, well-structured behavior** (`figures/adsb_peraircraft_phase.png`): near-constant phase (fixed bearing), fast sawtooth wraps (crossing bearing quickly), smooth ramps (gradual crossings).

**LESSON:** confirm sample format against an external anchor (file-size/duration vs the video; a real decoder) before concluding anything.

**Housekeeping:** `adsb_twochan.py` / `adsb_aoa.py` still default to the wrong 8-bit loader -- fix to SC16Q11 (TODO). `adsb_phase.py` is correct.

**Next (Experiment 4):** compute the "measured vs approximate two-antenna geometric phase" -- decode each aircraft's CPR position (pyModeS), compute the geometric inter-antenna phase from (receiver site, antenna baseline, aircraft bearing), fit the constant hardware offset, compare + residuals. Parameters: receiver ~ (41.8825, -87.6441); antenna geometry "RX2 ~4 ft east, 10 ft south of RX1".

---

## Experiment 4 + 5: measured-vs-geometry, and self-calibrated baseline (`scripts/adsb_geometry.py`)

Decode each aircraft's CPR position (pyModeS v2 `position_with_ref` @ receiver 41.8825,-87.6441), measure RX2-RX1 phase per message, compute the geometric inter-antenna phase from (az, el, baseline), compare.

**Exp 4 (geometric-phase overlay):** measured phase overlaid on the ASSUMED-geometry prediction (4 ft E, 10 ft S). Well-behaved aircraft match cleanly (A44238: measured and predicted both ~+125 deg, flat); fast crossers track the predicted sawtooth. `figures/exp4_measured_vs_geometry.png`.

**Exp 5 (self-calibrate the array):** jointly least-squares fit the baseline vector (dE,dN) + hardware offset to ALL coherent position messages (841 msgs, 38 aircraft), unwrapping each measurement around the current model and iterating 3x. Result:
- assumed : +4.0 ft E, -10.0 ft (S), |d|=3.28 m, residual RMS **93 deg**.
- FITTED  : **+4.0 ft E, -10.4 ft (S)**, |d|=3.40 m, residual RMS **74 deg**.
The aircraft RECOVER the hand-measured antenna geometry to within ~0.4 ft, and the fitted geometry explains the data better (93 -> 74 deg). A self-calibrating interferometer from opportunistic ADS-B. `figures/exp5_selfcal_baseline.png`.

**Why residual is ~74 deg (not tiny):** |d| ~ 12*lambda (heavily aliased) so small single-message CPR position errors -> large phase errors; bearing diversity poor (most aircraft 250-300 deg az, WSW toward O'Hare); elevation approximate; multipath. **Improvements:** the Dec-8 19-min capture (far more aircraft/bearings); interpolate positions so velocity/ident messages add points; per-aircraft offset; coherence weighting; down-weight long-range/low-elevation.

---

## Exp 5 tightened on the Dec-8 19-min capture (streaming, 3-D baseline)

Streamed 0-600 s of the Dec-8 capture in 60 s chunks (memory-bounded): **5880 coherent position messages across 95 aircraft, all bearings covered.**

Self-calibrated **3-D** baseline (fit dE,dN,dU + offset over all 5880 msgs, iterated):
- assumed : E=+4.0 N=-10.0 U=+0.0 ft, residual RMS 96.5 deg
- FITTED  : **E=+3.7 N=-10.0 U=+0.7 ft**, residual RMS 91.1 deg
=> antenna geometry recovered to ~0.3 ft, INCLUDING a small +0.7 ft vertical offset the hand-measured "4 ft E / 10 ft S" (horizontal-only) model omits.

**Residual diagnosis** (`figures/exp5_selfcal_baseline.png`, 4 panels):
- vs TIME: flat -> **NO phase drift** over 10 min (hardware offset stable; clock-shared pair confirmed).
- vs ELEVATION: flat, most aircraft < 10 deg -> vertical term minor.
- vs BEARING: steep per-aircraft streaks through +/-180 deg -> residual dominated by **azimuth error from single-message CPR positions, amplified by the ~12*lambda baseline** (dphi/daz ~ 75 deg per degree of bearing). NOT a geometry-model error.

**Conclusion:** the geometry self-cal is tight and robust; the ~91 deg per-message residual is position-accuracy-limited at this large baseline. **Next tighten:** per-aircraft CPR track smoothing (fit each aircraft's trajectory, use smoothed positions) to cut azimuth jitter; plus coherence-weighting and down-weighting long range / low elevation. (memmap instead of chunking would also let us run the full 19 min in one pass.)

---

## Exp 5 residual: clean step-by-step diagnosis (what limits ~75 deg)

Receiver location (41.8825, -87.6441) confirmed ACCURATE (not an error source).

One change at a time, each validated:
- **per-aircraft offset** (shared geometry + one offset per aircraft): residual 91 -> **76 deg**; geometry stable (E=+3.9 N=-10.3 U=+0.7 ft). Helped, but far less than a naive "it's all cycle offset" would predict.
- **tighter coherence gate 0.85 -> 0.95**: residual 76 -> **73 deg** (barely changed), geometry stable (E=+4.0 N=-10.4 U=+0.5 ft). So NOT measurement-SNR / phase-mis-assignment limited.
- Earlier, also ruled out: phase **drift** (flat vs time), position **jitter** (track smoothing didn't help), **receiver location** (confirmed accurate).

**Conclusion:** the ~73-76 deg per-message residual floor is set by the ~12*lambda baseline amplifying small WITHIN-track azimuth errors (single-message CPR position accuracy x 75 deg-of-phase-per-degree-of-bearing) plus low-elevation urban multipath (most aircraft < 10 deg el over Chicago). Both are fundamental to this large-baseline setup, and consistent with the reference residual panels (~+/-100 deg). The **geometry self-cal is the robust result** -- recovered to ~0.1-0.4 ft across every variation, matching the hand-measured 4 ft E / 10 ft S and adding a small +0.5-0.7 ft vertical offset the horizontal-only hand measurement omits, with no drift over 10 min.

Further residual reduction would need a bigger effort (even/odd-pair global CPR for cleaner positions; multipath mitigation) or a shorter baseline (hardware) -- not a quick knob.

---

## Exp 5 final step: even/odd-pair global CPR (position accuracy ruled OUT)

Replaced single-message `position_with_ref` with even/odd-pair GLOBAL CPR (~10 m) + interpolation to each phase time.
- FITTED geom: E=+3.9 N=-10.4 U=+0.5 ft, residual RMS **74.3 deg** (was 75.8 with single-message). Geometry STABLE.
- residual vs range: 0-15 km **95**, 15-30 **84**, 30-60 **70**, 60+ **67** deg -- STILL high near-range despite accurate positions.

=> **Position accuracy is NOT the residual limit.** Accurate even/odd-pair positions did not reduce it. The floor (~67 deg range-independent, higher near/high-elevation) is fundamental measurement physics: low-elevation urban **multipath** (dominant) + elevation/altitude modeling at close range (near aircraft sit higher -> cos(el)/vertical-baseline/altitude errors matter more).

**RESIDUAL INVESTIGATION COMPLETE.** Exhaustively ruled out, one at a time: drift, position jitter, receiver location, measurement SNR, position accuracy. The ~74 deg residual is multipath/fundamental (matches the reference +/-100 deg). The **geometry self-cal (E~+3.9, N~-10.3, U~+0.6 ft) is the robust deliverable** -- stable across every variation, recovers the hand-measured 4 ft E / 10 ft S, adds a +0.5-0.7 ft vertical offset the hand measurement omits, with no drift over 10 min.

---

## 3-channel check: RX_RTLSDR1 is NOT coherent (elevation extension not viable)

RX_RTLSDR1 (Dec-14 session) = cu8, 288 s, decodes real 1090 ADS-B (same planes). But vs rx1:
- inter-channel LO frequency offset **+2053 Hz** (the rx1/rx2 pair was 0 Hz / shared clock).
- welch coherence max **0.19** (pair was 0.99); after derotating the 2 kHz offset, only 0.34; 0.1 s-block coherence median **0.06**.
=> independent RTL dongle (own LO + clock + phase noise), NOT phase-coherent with the pair, not salvageable by derotation.

**3-channel / elevation AoA is NOT viable with this data** -- needs a 3rd channel sharing the pair's clock+LO, which doesn't exist here. (Elevation is still available as a PREDICTED quantity from each aircraft's decoded 3-D position, which the geometry model already uses; what's missing is an independent MEASUREMENT.) The cheap coherence check correctly closed this before any pipeline was built.

---

## Exp 6 (per-aircraft RF signature): carrier-offset fingerprint WORKS

fs re-checked FROM THE SIGNAL (not assumed): median 2.411, mean 2.405 MSPS over 120 msgs -> 2.4 MSPS correct to ~0.3-0.5%. fs-independent for AoA/geometry; used as-is here.

Rate limit (honest): 0.5 us pulse ~ 2 MHz BW > +/-1.2 MHz Nyquist at 2.4 MSPS, so fine PULSE-SHAPE / rise-time distortion is NOT recoverable (needs >=4-5 MSPS, ideally 8-20). But carrier offset / amplitude / coherence ARE (slow quantities).

`scripts/adsb_distortion.py` -- carrier_fit(): ML carrier offset over each message's pulse samples, |sum z exp(-j2pi f t)|, + coherence. On 1008 clean (non-collided) msgs, 110 aircraft, carrier-fit coherence **0.99**:
- aircraft are **distinguishable by carrier offset**: A0932E -15 kHz, A44238 **+196 kHz** (off-nominal transponder), AD00E3 +11 kHz, AD5FEA +22 kHz (**std 4.5 kHz** -- precise). Histogram shows clean per-aircraft clusters.
=> a real per-airframe RF **fingerprint** extracted from the IQ, stable per aircraft, distinct across aircraft. `figures/exp6_carrier_offset.png`.

Also found: dense traffic -> most messages COLLIDE (~1008 clean of 4417); collision/SIC handling is a real sub-topic.

Open question (capture setup): do any captures exist at >=4-5 MSPS? That would unlock pulse-shape distortion (and better AoA timing).

## Exp 6 extras: equivalent-time pulse shape + 173-aircraft fingerprint

**Equivalent-time pulse reconstruction** ("defying" the single-shot Nyquist limit): the ADS-B pulse REPEATS, and each message's timing hits a different sub-sample phase. Aligning each message sub-sample (parabolic preamble-corr refine) and pooling 1399 msgs x 4 preamble pulses = 33,576 samples -> reconstructs the 0.5 us pulse at **~0.017 us** resolution (25x finer than the 0.417 us sample period), measured 10-90% rise ~372 ns. `figures/exp6_pulse_shape.png`. Honest caveat: it's the RECEIVER-BANDLIMITED pulse (content > +/-1.2 MHz was filtered before the ADC, so the true ~0.1 us transponder edge shows as ~372 ns) -- but the pulse SHAPE is recovered, which had earlier been called impossible.

**Carrier fingerprint, expanded:** the "4 aircraft" earlier was just a >=40-clean-msg plot cutoff. Over 120 s: 173 aircraft, 51 with >=8 clean msgs. Most transponders cluster within +/-30 kHz of nominal; clear outliers (A44238 +196 kHz, others +62 kHz); A0B659 dead-stable at -28 kHz +/- 2 kHz. The spread across aircraft is the RF fingerprint. `figures/exp6_carrier_offset.png`.

---

## Dashboard (all aircraft) + the headline number: SUB-DEGREE AoA

`scripts/adsb_dashboard.py` -- one view of the whole pipeline on ALL decoded aircraft (Dec-14, 240 s): map of 50 tracks, measured-vs-true bearing, carrier fingerprint, bearing-error vs azimuth. `figures/dashboard.png`.

**KEY RESULT:** once the 12*lambda cycle is resolved against the ADS-B position, the MEASURED AoA bearing matches truth to **median 0.34 deg, RMS 1.15 deg** (n=2234 msgs, 50 aircraft). The large baseline that makes the phase residual look "ugly" (56 deg phase here) is exactly what delivers sub-degree BEARING resolution: dphi/dtheta ~ 75 deg-phase per deg-bearing, so 56 deg phase ~ 0.7 deg bearing near broadside. Self-cal here: E=+3.4, N=-10.8, U=-0.2 ft (consistent with all prior runs).

HONEST CAVEATS: (1) the cycle is resolved USING the ADS-B position, so this is a precision/consistency validation of the measurement, not blind (ab-initio) DF -- blind cycle resolution at 12*lambda is a separate hard problem. (2) Azimuth coverage has a gap (~90-170 deg): traffic was mostly W/SW this window -> poor diversity there. (3) Accuracy degrades toward endfire (small dphi/dtheta), visible in panel D.

---

## Deep-mining sweep (parallel analysis) + independent verification

Ran an 8-angle parallel mining pass on the coherent capture. Then independently re-checked the two headline "cool" claims:

**VERIFIED -- 2-channel beamforming recovers messages NEITHER channel decodes.** Fresh 15 s chunk (Dec-8 @120s), beam y=z1-e^{j phi}z2 over 16 phi: rx1 1562, rx2 1156, single-union 2037, BEAM-union 2520, NEW=650 (+61% over best single channel). NEW msgs are real aircraft (valid ICAO, sane TCs). This is the "loudest in the room" SIC/beamforming idea. HONEST: most of the gain is two-antenna DIVERSITY/combining; true collision-nulling is capped at ~8 dB by 12lambda multipath (coherence 0.92). Proof-of-concept: msg a0b88d decodes at 3 narrow beam phi but in NEITHER channel alone = genuine spatial null.

**NOT reproduced -- Doppler-from-carrier.** An initial pass reported per-aircraft carrier offset tracks ADS-B radial velocity (abf09e detrended r=0.30, p<1e-4; fleet slope ~1). An independent re-check (coherence+MAD gated) got abf09e r_det=-0.11 p=0.27, a6ed7f -0.005, a05e02 +0.07 -- all null. My per-message carrier scatter is ~2-3 kHz vs the ~0.6 kHz Doppler, so the estimator can't see it. Downgrading Doppler to a PROMISING LEAD needing a better carrier estimator -- NOT a confirmed result. (The fixed per-transponder fingerprint, -27.8..+196 kHz, is solid independent of this.)

**Other measured-solid findings (well-evidenced, not each independently re-verified):** directional frequency-selective multipath fingerprinting a reflector ~N of the antenna (ripple 37deg N vs 11deg SW, range/el-controlled); rx2/rx1 amplitude ratio swings ~17 dB with azimuth (r=-0.86, 40 aircraft) = an amplitude-only bearing cue; the "quiet" 95.5% of the band holds a coherent 74.192 kHz spur comb + a +-319 kHz pair usable as a free inter-channel phase reference; ADS-B is only ~13-17% of 1090 traffic (TCAS DF0 dominates 270-370/s); ~59-65 ns coherent inter-channel preamble-timing repeatability at 2.4 MSPS (~1/7 sample; corrected 2026-12-19 from a mis-stated "23 ns / 1/18 sample" -- a sample->us unit error that understated it ~2.4x); envelope-TDOA can't do AoA here (geom delay 11ns << ~59-65ns timing noise -- the conclusion only strengthens) -> carrier-phase is the only AoA path; ICAO 39d2a3 broadcasts ident+status 282 s but NEVER position/velocity (suppressed position); pulse SHAPE is a null fingerprint at 2.4 MSPS but transmitter phase-noise separates aircraft (3.9-26 deg) and A0B659 shows a repeatable +5 kHz intra-burst chirp.

## Doppler: four metrics, honest verdict

Follow-up: try harder (Doppler is physically there, ~+-330 Hz abf09e). Improved carrier estimator (envelope>0.35max, 2 Hz grid) -> a0b659 per-msg MAD 285 Hz (agent ~197, close), but abf09e 1171 Hz (collision-limited). Four tests:
1. per-message raw corr (no gate): contaminated (99 kHz swing from collisions).
2. per-message detrended + coh/MAD gate: abf09e r=-0.11 p=0.27, a6ed7f/a05e02 null.
3. fleet-slope (carrier_slope vs doppler_slope, 41 aircraft): slope +0.36 r=-0.03; high-SNR-6 slope -0.24. Washes out fleet-wide, BUT 3 cleanest aircraft track (abf09e -3.7 vs -4.0, a05e02 -2.4 vs -2.7, a0b659 -1.3 vs -0.8 Hz/s).
4. POOLED within-aircraft over 5482 msgs: slope +0.74 +/- 0.28, r=+0.036, permutation p=0.0035. `figures/mine_doppler_pooled.png`.

VERDICT: Doppler is REAL in the carrier at population level (slope ~0.74, p=0.003, correct direction, consistent with physical gain 1) but NOT cleanly recoverable per-aircraft here -- per-message carrier precision is collision-limited (~1 kHz for fast aircraft) vs the ~300 Hz Doppler. The initial r=0.92 was 5 hand-picked aircraft and overstated robustness. Caveat: the weak pooled correlation could be partly SNR-dependent estimator bias (SNR changes as aircraft approach/recede), not purely Doppler. Needs bit-aided coherent demod + 2-ch combining or a higher-rate/less-congested capture to extract cleanly.

## Iterative TEMPORAL SIC: honest NEGATIVE (pivot to spatial)

Built `scripts/adsb_sic.py` (reconstruct each decoded msg's ideal PPM waveform from its bits, fit carrier+gain, subtract, re-decode residual, iterate). Validation gate killed it: single-message cancellation ~0 dB. Debugged thoroughly:
- preamble-only align (adsb_sic.align_frac, +-60 search) locks onto strong NEIGHBOR pulses in dense traffic, not the decoded msg's preamble (symptom: "strongest" msgs have 0.7 preamble but 0.04 data; same hex recurs).
- Full-waveform joint lag+carrier+gain search on the 8 DATA-strongest isolated msgs: median best-case cancellation 0.9 dB (one hit 5.6 dB), env-cov corr <=0.36.
VERDICT: single-channel temporal waveform-subtraction SIC is DEFEATED on this 2.4 MSPS dense capture. Reasons: (1) 0.5us pulse = 1.2 samples -> can't model the bandlimited pulse shape well enough to cancel; (2) every data region overlaps other aircraft; (3) dump1090's capture effect already decodes through collisions. This is WHY the decode-only approaches just use dump1090 rather than SIC. The SIC that works here is SPATIAL (verified: 2-ch beamforming +61%, nulls an interferer's bearing to recover a buried victim). `figures/sic_iterative.png` shows the honest null (0 recovered). Reusable primitive stays in adsb_sic.py but temporal SIC is not pursued further.

## Exploratory direction A: physical-layer ADS-B anti-spoofing (`scripts/adsb_fingerprint.py`)

ADS-B has no authentication; spoof detection is the goal of a decode-only spoofing approach that only has the decoded bits. From the coherent IQ, two features a ground spoofer can't fake:
- CARRIER fingerprint (transponder crystal offset): 47 aircraft stable, 224 kHz fleet spread. Spoof ROC (genuine vs relabelled-ID) AUC=0.865 -- MODERATE only: fleet clusters near centre + collisions fatten the genuine tail, so at 1% false-alarm just 17% of naive spoofers caught. Catches gross hardware mismatches, not a careful spoofer claiming a central-offset aircraft.
- AoA-CONSISTENCY (decisive): a real aircraft's measured inter-channel phase tracks its CLAIMED position geometry; median corr 0.97, 25/34 planes >0.8 (e.g. a6ed7f sweeps ~6000 deg of phase across its pass, r=1.00). A fixed ground spoofer radiates ONE bearing -> constant phase -> r~0 while its faked position moves. Unspoofable without the spoofer fielding its own phased array to physically recreate the trajectory.
`figures/fingerprint_antispoof.png`. Verdict: carrier = weak-ish screen, AoA-consistency = strong authenticator. Next: D (passive bistatic radar), then B (radio camera), C (reflector).

## Exploratory direction D: passive bistatic radar (cross-ambiguity on an ADS-B illuminator)

Used a strong isolated ADS-B burst as an illuminator of opportunity; formed the cross-ambiguity function CAF(tau,fd)=sum surv*conj(ref shifted)*exp(-j2pi fd t) (rx1 ref -> rx2 surv), tau in bistatic extra-range, fd Doppler. `figures/bistatic_caf.png`.
- WORKS: direct path (illuminator aircraft) cleanly detected at tau=0, fd=+1350 Hz; bearing available from the two channels. The passive-radar processing core is demonstrated on 1090 MHz.
- HONEST NEGATIVE on echoes: a -6.5 dB "return" at tau=7 samples was verified to be the ADS-B waveform's OWN autocorrelation sidelobe (auto-corr at tau=7 = -6.8 dB, identical). ADS-B's peak ambiguity sidelobe is -4.7 dB (preamble + regular PPM structure) -> any echo within ~5 km is masked; plus 125 m/sample range resolution (2.4 MHz BW) and weak RCS/r^2 returns.
VERDICT: passive-radar PRINCIPLE demonstrated, but ADS-B is a POOR illuminator (pulsed/structured -> bad ambiguity). This is exactly why real passive radar uses CONTINUOUS FM/TV illuminators -- which is what the MATLAB bistatic reference example and the FM-band captures are for. Echo detection would need a continuous illuminator or long coherent integration, not this capture.

## Exploratory directions B & C

B (RADIO CAMERA, `figures/radio_camera.png`): per-message inter-channel phase -> aliased bearing comb (~23 ghosts/plane at 12 lambda); plotted vs time with ADS-B true bearings overlaid. True bearing lands on a comb line 64% of messages (vs ~37% chance) -> array genuinely measures bearing but 12 lambda ambiguity needs ADS-B/more elements to dealias. Honest about aliasing; visually shows real aircraft tracks emerging from the comb.

C (RF SITE MAP, `figures/rf_sitemap.png`): high-SNR (peak>0.25) per-message coherence + rx2/rx1 amplitude vs aircraft azimuth (1312 msgs). Multipath (1-coherence) peaks toward ~0-10 deg (NORTH) -> reflector due north, INDEPENDENTLY confirming the deep-mining coherence-anomaly finding (different method). rx2-rx1 amplitude swings +5.5 dB @190 deg to -14 dB @50 deg = structural pattern/blockage asymmetry between the two antenna installs. Caveat: N bins are thin (traffic mostly W/SW). Did NOT geolocate the antenna via an external map (privacy); cross-check the site for a structure ~N.

All four exploratory directions done (A anti-spoof, D bistatic, B radio-camera, C site-map). Scorecard: A AoA-consistency anti-spoof = decisive & novel; B radio camera = works, aliasing-limited; C reflector = located to ~N, cross-confirmed; D passive bistatic = processing works but ADS-B is a poor illuminator (negative w/ reason). A carrier-fingerprint = moderate (AUC 0.865). Doppler (earlier) = real at population level only.

## Exploratory direction D (redux): FM passive bistatic radar (make it work)

Ran passive bistatic radar on the FM capture `ie497_hls_sdr_aoa/data/capture02.sink` (2-ch complex64, fs~12.53 MHz). Illuminator = strongest FM station at -4.10 MHz from center (~95.9 MHz). Chain: downconvert+decimate to 250 kHz -> ref=ch0, surv=ch1 -> ECA direct-path/clutter cancellation -> range-Doppler cross-ambiguity (2 s coherent x3 incoherent). `figures/fm_passive_radar.png`.
- METHOD WORKS (big win over ADS-B illuminator): 63.5 dB direct-path/clutter suppression; clean range-Doppler map; NO illuminator-ambiguity disaster (FM ambiguity is good, unlike ADS-B's -4.7 dB sidelobes). The full passive-radar signal chain runs end to end.
- NO CONFIRMED AIRCRAFT: energy is dominated by ground clutter (0 Hz +-100 Hz Doppler spread, <30 km) + FM content ambiguity streaks. Strongest off-clutter blip (14 km, -26 Hz = -40 m/s, 18 dB over median floor) sits INSIDE the clutter fan, not isolated -> not a credible target.
- LIMITS (honest): (1) two CO-LOCATED omni antennas -- real passive radar needs a directional reference antenna toward the tower + a surveillance antenna toward the sky for clutter/direct rejection; (2) modest FM illumination + small-array sensitivity; (3) NO simultaneous ADS-B for the FM capture, so even a real target can't be verified. 
VERDICT: FM is the RIGHT illuminator (vs ADS-B); infrastructure built & validated; aircraft detection needs a purpose-built capture (proper 2-antenna geometry + simultaneous ADS-B ground truth). Real step forward from "wrong illuminator", but an honest no-detection on this hobbyist capture.

## COMBINE: layered integrity monitor + an HONEST CORRECTION to A

Built `scripts/adsb_integrity.py` to FUSE the physical-layer checks (carrier fingerprint + AoA-consistency + amplitude-pattern) into one spoof detector, with a proper simulated spoofer (fixed ground bearing, faking a moving track) and a genuine-vs-spoof threat matrix. Doing this PROPERLY corrected an overclaim from the A writeup:
- A claimed AoA-consistency is a "decisive" anti-spoof (showed genuine aircraft track their claimed geometry at r=0.97). The TRACKING is real, but A never simulated a spoofer. When you do: at 12 lambda the GENUINE phase residual is already ~74 deg (aliasing+multipath), vs ~104 deg for a static spoofer faking a moving track -> MODEST margin. AoA-consistency alone catches only ~12-36% of static-bearing spoofers at low false-alarm (and only for aircraft that traverse bearing). My earlier m_un=p+wrap(dphi-p) "correlation" was invalid -- it is constructed to follow p, so it is high for a spoofer too; the valid statistic is the wrapped-phase residual RMS.
- Carrier fingerprint: catches ~67% of NAIVE spoofers (wrong carrier), 0% of carrier-CALIBRATED ones.
- Combined (>=1 check, ~8% FA): naive spoofer ~71% caught; carrier-calibrated ~17% (36% if the faked track moves); RESIDUAL HOLE = calibrated spoofer faking a near-overhead non-moving track escapes all physical checks here.
HONEST VERDICT: the layered monitor is a real defense-in-depth framework and does something decode-only pipelines can't, but it RAISES THE BAR rather than solving spoofing; the AoA margin is limited by 12 lambda aliasing noise. To make it strong: shorter baseline (cleaner per-msg bearing) or more independent features (timing, absolute power, multipath signature). `figures/integrity_fusion.png` (NOTE: panel-1 subtitle "AoA kills the calibrated one" overstates -- AoA only ~17%; the figure's framing is more optimistic than the numbers).

## Anti-spoof REDEEMED via von Mises GLRT + figures fixed

Fixed the two overstated figure titles (`fingerprint_antispoof.png`: "decisive"->honest "real tracking, modest spoof margin"; `integrity_fusion.png`: rebuilt, see below).

Key point: the weak anti-spoof (~17%) used the WRONG statistic -- wrapped-residual RMS measures goodness-of-fit to H0 (genuine) only and throws away H1 (static spoofer). Implemented the coherence-weighted **von Mises GLRT** (`scripts/adsb_integrity.py`):
  Lambda = |sum_k kap_k e^{j(dphi_k - p_k)}|  -  |sum_k kap_k e^{j dphi_k}|,  kap_k = coh^2/(1-coh^2)
  (term1 = alignment with CLAIMED track; term2 = alignment with a STATIC source; Lambda>0 genuine, <0 spoofer).
RESULT (24 tracks, vs a carrier-CALIBRATED spoofer that defeats carrier fingerprinting): AoA detection **AUC 0.717 (old RMS) -> 0.974 (GLRT)**. Combined (GLRT OR carrier) catches 100% of naive and **92% of carrier-calibrated** spoofers; **100% of the geometrically-identifiable** tracks. Residual hole now ANALYTIC: near-overhead/radial tracks (identifiability I_track = 1 - |sum kap e^{jp}|/sum kap < 0.5; 3/24 here) -> genuine & spoofer Lambda both ~0. This REDEEMS the earlier weak anti-spoof result: AoA-consistency IS a strong anti-spoof with the right (likelihood-ratio) statistic; the earlier "modest ~17%" was a detector-design error, not a fundamental limit. Honest caveat: spoofer modeled as a single static/slow source; a coordinated multi-transmitter or fast-vehicle spoofer needs the moving-source GLRT variant (max over slow angular rate). `figures/integrity_fusion.png` rebuilt (GLRT hist / ROC / blind-zone).

## EXPERIMENT A: complex-weight collision separation (GEVD mechanism), VERIFIED

`scripts/adsb_separation.py`. Mechanism: a phase-only (unit-modulus) beamformer can't null an interferer the two antennas see at DIFFERENT amplitude (rho!=1); the 17 dB azimuth pattern (Finding 11a) means rho is usually far from 1 -> that, not just multipath, caps Finding-11b at ~8 dB.
- MECHANISM (64 strong msgs, Dec-8): amplitude imbalance rho=|x2/x1| median 0.39 (10-90% ~0.14-1.0). Per-message interferer null depth: phase-only MEDIAN -3.6 dB (actually AMPLIFIES when rho<<1!) -> COMPLEX weight (w=h, matches amp+phase) +12.1 dB. **+16 dB gain**, bigger than the ~8 dB estimate (rho more extreme here). 77% of bearings have >3 dB imbalance.
- REAL RECOVERY (15 s, in-place): single-channel union 2037 DF17; phase-only scan (|w|=1, 8 dirs) recovers +586 collision-masked messages; COMPLEX scan (rho x phase, 40) recovers **+915 (1.56x)**, of which **329 phase-only misses entirely**. All in-place on the real capture (no synthetic/context issues; dump1090 needs ~700 samples real pre-context so snippet-spliced synthetic collisions don't decode -- confirmed).
VERDICT: moving phase-only -> complex-weight spatial separation recovers ~1.6x more overlapping ADS-B, and explains+fixes the Finding-11b 8 dB cap. Strongest single upgrade to the beamforming result; directly actionable. `figures/collision_separation.png`. (Full 2x2 GEVD two-source unmix into both-decodable is the next step; blocked only by the pre-context decode quirk, solvable with in-place injection.)

## EXPERIMENT B: ADS-B-free 12-lambda de-aliasing — HONEST NEGATIVE (simple approach)

`scripts/adsb_blind_bearing.py`. Learned the rx2/rx1 amplitude pattern + baseline on Dec-8, evaluated on Dec-14 with positions HIDDEN. Per message: generate the ~48 grating-lobe candidate azimuths from wrapped phase, score by amplitude-pattern match (emission), Viterbi over the track for temporal continuity.
RESULT (1549 test msgs, median 48 candidates spaced ~7.5 deg): branch-selection accuracy (within 8 deg) = random 2.8% / amplitude-only 4.3% / **amplitude+continuity 6.0%**; median bearing error 54 deg. Barely beats random.
WHY IT FAILS: 48 candidates too dense; the amplitude pattern (17 dB swing but NON-monotonic, 3.3 dB residual, same ratio at 2 azimuths) only localizes to +/-30-45 deg = ~10 candidates, not 1; el~0 approximation adds error for higher-elevation aircraft. Confirms the expected difficulty: adjacent branches differ only ~0.79 deg across the 2.4 MHz band.
NEXT (untried, the promising path): a KINEMATIC RTK-style search -- ONE integer cycle offset m per trajectory under a constant-velocity model (known baro-altitude from DF0/DF4), 1D integer search where wrong m violates trajectory curvature + the amplitude curve. Far more constrained than per-message amplitude. `figures/blind_bearing.png` (title corrected to NEGATIVE).

## EXPERIMENT C (feasibility): RX3 is NOT dead — reverses the earlier dismissal

A second look at writing off RX_RTLSDR1 (the independent non-coherent dongle). Feasibility check (first 40 s, RX3 decoded as UC8/cu8 @ 2.4 MSPS, 288 s, same session):
- RX3 decodes 579 DF17 / 18 aircraft (less sensitive than rx1's 2729/66) but shares the session: **16 common aircraft, 264 identical (same-112-bit) messages** = plenty of shared timing-reference bursts.
- RX3<->rx1 timestamp offset is a STABLE CONSTANT (median -840938 samples = fixed file-start difference) with **IQR only ~118 samples (~49 us)** -> the sample clocks are matchable (little relative drift over 40 s). (The -128493 ppm "drift" is a polyfit artifact from duplicate-hex timestamp outliers, not real.)
VERDICT: RX3 timing-matchable; Finding-2's "unusable" was premature (that was about raw carrier COHERENCE, which is still killed by the +2053 Hz free-running LO). The next build: per-common-burst cross-ambiguity to estimate the relative clock+LO state, RTS/Kalman smooth it over the ~2 ms-spaced bursts, and test whether carrier phase can be predicted for held-out aircraft over ms gaps -> if yes, a software-synced 3-element array (azimuth+elevation). Not yet built.

## EXPERIMENT B, strong version (kinematic): still NEGATIVE, but diagnoses the real limit

Follow-up on B. Tested the stronger kinematic approach. Feasibility first: true geometric phase steps <180 deg between consecutive messages ~100% of the time (phase IS unwrappable), and naive cumulative unwrap tracks true geometry for 34% of aircraft (the rest fail from cycle slips due to 68 deg per-msg noise, NOT physics). So the 48-way per-message ambiguity collapses to ONE global offset.
BUT the kinematic constant-velocity grid-fit (`scripts/adsb_kinematic.py`, 4-param E0/N0/vE/vN at known baro-height, circular phase score + amplitude tie-break) on Dec-14 (positions hidden): 5.8% within 10 deg vs 5.0% random, median err 126 deg, 5/35 aircraft solved well. Barely beats random.
ROOT CAUSE (fundamental, not fixable by processing): after unwrapping, the GLOBAL offset / absolute branch can't be pinned -- grating lobes are ~7.5 deg apart but the amplitude cue only localizes to +/-30-45 deg, so ~5-6 grating candidates always survive inside the amplitude window. The 17 dB amplitude pattern is too COARSE relative to the 23-fold aliasing.
VERDICT: ADS-B-free bearing at 12 lambda / 2 elements / 1 frequency is gated on SPATIAL DIVERSITY, not processing. The unlock = a 3rd element (Experiment C / RX3) or a shorter baseline, which breaks the grating tie. B and C are the same problem. `figures/kinematic_bearing.png`.

## EXPERIMENT C (full): RX3 within-burst coherence PROVEN; across-burst phase-lock = open

Foundational test (45 s, 289 common DF17 across RX3/rx1; 31 cleanly measured): matched common bursts, envelope-aligned waveforms, estimated per-burst LO offset, derotated, measured inter-receiver coherence.
- RX3-rx1 LO offset: noisy per-burst (median 3930 Hz, wide IQR -- kHz carrier estimator + collisions), but derotation IMPROVES coherence 0.73 -> 0.81, confirming a real correctable offset.
- **WITHIN-BURST inter-receiver coherence after LO-derotation: median 0.81, 87% of bursts > 0.5.** => RX3's free-running oscillator is stable enough over 120 us to be coherently combined with the pair. A 3-element array is PHYSICALLY REAL. This REVERSES Finding-2's "RX3 unusable".
- OPEN (the barrier): using RX3 for AoA needs its ABSOLUTE LO phase per burst, which is random (free-running). Common DF17 refs are ~0.15 s apart; 2 kHz LO wraps ~300x between them -> phase can't be interpolated. Needs DENSE (~2 ms) refs from ALL Mode-S preambles (not just decoded DF17) + a Kalman/RTS phase tracker. Not built; whether the oscillator phase-noise stays <90 deg over 2 ms is the decisive untested question (within-burst 0.81 over 120 us -> ~35 deg RMS; extrapolating as sqrt(t) to 2 ms gives ~140 deg, MARGINAL -> needs the actual measurement with dense refs).
VERDICT: C is a real PARTIAL success -- RX3 proven coherent-capable (big step past "dead"), but the full 3-element AoA needs the dense-reference LO tracker, which is the next build and genuinely uncertain. Also note: a working RX3 is exactly what would break the Experiment-B grating ambiguity.

## EXPERIMENT C (full Kalman): RX3 LOCKABLE -- 3-element array feasible (earlier pessimism WRONG)

Decisive LO-trackability test (60 s, 51 high-coh common bursts, median gap 746 ms): searched LO frequency for across-burst phase coherence |sum w e^{j(phi-2pi f t)}|. Found a SHARP peak: C=0.44 at a well-defined LO freq, vs chance 0.12 (99th pct 0.29) -> the inter-receiver phase IS a trackable LO ramp even over 0.7 s gaps. The earlier "~140 deg over 2 ms, marginal" estimate was incorrect.
Joint fit (41 common bursts WITH positions): fit rx3 antenna baseline + LO freq to remove geometry -> lock coherence rises to **C=0.58** (residual phase scatter ~60 deg, comparable to the coherent pair's own ~74 deg per-msg noise). Recovered rx3 baseline ~(+6 E,+5 N) m but CLAMPED at the +-6 m grid edge -> true baseline larger; a wider search + time-varying Kalman (vs this single global LO) would improve C further.
VERDICT: **RX3 is software-lockable to the coherent pair -> a 3-ELEMENT array is FEASIBLE.** This (a) fully reverses Finding-2's "unusable", (b) is the missing spatial diversity that breaks Experiment-B's grating ambiguity, (c) enables elevation (2-D AoA). Remaining to make it operational: wider baseline search + RTS/Kalman LO tracking (drift) + validation on held-out aircraft; the hard feasibility question is now answered YES.

## EXPERIMENT D: self-cal baseline CROSS-DATE validation (VALIDATED)

`scripts/adsb_crossdate.py` (a cross-date check). Fit the self-cal baseline on Dec-8, FREEZE it, apply to Dec-14 with no geometry refit (per-aircraft offset only); compare to Dec-14's own fit.
- Dec-8 baseline: E=+3.4, N=-9.9, U=-0.7 ft. Dec-14 own: E=+3.3, N=-9.7, U=-0.1 ft.
- **Horizontal baseline agrees to 0.1 ft (~3 cm) across the 6-day gap.** Frozen Dec-8 baseline applied to Dec-14: phase-resid 73 deg (vs 72 own), AoA 1.41 deg (vs 1.37 own) -- essentially identical.
VERDICT: VALIDATED -- the self-cal recovers REAL, REPRODUCIBLE hardware geometry (horizontal to 0.1 ft cross-session), not per-recording overfit. This validates across dates without refitting. Soft spot (honest): the VERTICAL offset differs 0.6 ft between sessions (dU is weakly constrained) -- the term to flag for physical verification; the +0.6 ft vertical should be treated as uncertain. Other D items (empirical-pulse SIC) not run.

## EXPERIMENT C (operational): held-out test FAILS -> corrects the earlier C "win"

Built the operational lock with HELD-OUT validation (`scripts/adsb_rx3_lock.py`): fit RX3 baseline + LO(f0,fdot) + hw on 70% of common bursts, PREDICT the phase of the held-out 30% (120 s, 63 common bursts).
RESULT: train phase-prediction 65 deg -> **HELD-OUT 96 deg**; predicted vs measured held-out phases are UNCORRELATED (error histogram ~uniform +/-150 deg). VERDICT: the lock does NOT generalize -- it OVERFITS.
This CORRECTS the earlier "C=0.58 -> lockable/feasible" claim: that C was an IN-SAMPLE fit. The operational (held-out) test is the truth, and it fails. ROOT CAUSE: common DF17 bursts are ~0.5-1/s (0.7-2 s gaps); the 2 kHz LO advances ~1000+ cycles per gap -> the LO frequency is ALIASED (aliases spaced ~1.4 Hz), so many (baseline, LO) solutions fit the training bursts equally and the chosen one is arbitrary -> no generalization. More sparse bursts won't fix aliasing.
HONEST STATUS of RX3: within-burst coherence 0.81 is real (RX3 coherent over 120 us); but it CANNOT be operationally phase-locked with the sparse common-DF17 references. The fix -- DENSE references from ALL Mode-S preambles (~491/s, 2 ms gaps, aliases spaced ~500 Hz = unambiguous) -- is REQUIRED and remains UNTESTED; whether it works hinges on oscillator phase noise staying <90 deg over 2 ms (within-burst 0.81 over 120 us extrapolates to ~marginal). So the 3-element array is NOT demonstrated; the honest next step is the dense-reference tracker. `figures/rx3_operational_lock.png` (title states the FAIL/overfit verdict).

## EXPERIMENT C (dense-reference tracker): CONFIRMED NEGATIVE (verified 2 methods x 4 seeds + first-principles)

Built the dense-reference tracker. Detected ALL Mode-S preambles via envelope-template correlation (rx1 2640/s, rx3 8800/s), time-matched across receivers -> 3103 matched bursts (103/s, 5.8 ms gaps, 15x denser than the 7/s common DF17). Measured per-burst LO offset from the cross-signal frequency carrier_rx3-carrier_rx1 (GEOMETRY-FREE: aircraft carrier + Doppler cancel). This gave the CORRECT LO offset median +2085 Hz (matches the original +2053 finding; proves the earlier sparse fits at -5307/-4654 Hz were ALIASED artifacts).
HELD-OUT TEST: integrate the dense f_LO track -> cumulative LO phase; predict held-out DF17 anchor phases. Result: train 52 deg -> **HELD-OUT 94-105 deg across 4 seeds** (sparse method 96; random ~104). NO improvement -> NOT lockable.
FIRST-PRINCIPLES CONFIRMATION: per-burst f_LO scatter ~2500 Hz -> even 626 dense samples pin the mean LO to only ~100 Hz; integrating a 2085 Hz LO to predict phase over 30 s needs f_LO to ~0.01 Hz (a 0.1 Hz error = 3 phase cycles over 30 s). The free-running ~2 kHz LO is too fast to track at the precision 120-us low-cost-dongle bursts provide. Within-burst coherence 0.81 (over 120 us) does NOT extend across bursts.
FINAL VERDICT (robust, tested before concluding this time): **RX3 is NOT usable as a software-synced 3rd element with this hardware.** A 3-element array needs the 3rd channel to SHARE a clock/LO (a real coherent receiver like the rx1/rx2 pair) or a hardware reference tone; software sync of a free-running 2 kHz-offset dongle fails. This also means the Experiment-B 12-lambda grating ambiguity cannot be broken via RX3. Earlier "C=0.58 -> feasible" was in-sample overfit and is fully retracted.

## Doppler "speed gun": per-aircraft radial velocity from the carrier (UPGRADES the population-level Doppler result)

`scripts/adsb_doppler.py`. For each CRC-valid DF17 burst, fit the carrier frequency from the raw IQ (coarse +/-300 kHz grid -> 2 Hz fine grid over the high-SNR pulse samples). Across one aircraft's pass the carrier = fixed transponder offset + Doppler; subtract the per-aircraft median offset -> Doppler, and compare to the Doppler predicted from the aircraft's own ADS-B velocity projected on the line of sight (f_d = -f0 * v.u_hat / c).

RESULT (Dec-14): for the **11 aircraft with the largest predicted Doppler swing (>650 Hz), measured vs predicted carrier Doppler correlates at r = 0.73-0.91 (median ~0.82)**, e.g. ab8180 0.91, ad00e3 0.90, ad5fea 0.88, a6ed7f 0.87, a05e02 0.86. Each carrier sweeps from positive (approaching) through zero to negative (receding), crossing its **rest frequency exactly at closest approach** (zero radial velocity). `figures/doppler_speedgun.png`.

This **UPGRADES the earlier "Doppler: four metrics, honest verdict"** entry, which concluded Doppler was "REAL at population level but NOT cleanly recoverable per-aircraft." That pessimism was target selection + a coarse estimator: picking aircraft with a large Doppler swing (close crossers / fast radial motion) and a fine 2 Hz carrier fit makes the per-aircraft Doppler unmistakable. The carrier is measured independently of the decoded velocity, so the ADS-B comparison is a genuine cross-check (not circular), though it is validated-against-ADS-B, not blind.

HONEST LIMITS:
- Works only for aircraft whose Doppler swing clears the ~0.3 kHz per-message carrier scatter; distant aircraft with a small swing show r ~ 0 (nothing to measure). The red scatter per point is real carrier-estimator noise (collisions / low SNR) -- the TREND tracks the prediction, individual points do not.
- **Blind flyby fit = DEGENERATE (negative).** Fitting the flyby Doppler shape (speed + closest-approach range + CPA time) with NO ADS-B is under-constrained at this noise/coverage: a05e02 blind speed 259 kt (ADS-B 284 kt, ok) but a6ed7f ran to the bound (776 kt, nonsense), and miss-distances were off (1.4-14 km vs ~8 km truth). Speed/miss-distance trade off in the curve. NOT claimed.

## RX3-as-diversity: controlled NEGATIVE (salvage attempt fails too)

Decoded all three receivers on Dec-14 and matched by message content (clock-independent): rx1 14264 distinct DF17, rx2 13040, **RX3 (RTL) only 2636**. Messages RX3 recovered that the rx1-OR-rx2 union MISSED: **156 (+0.8%), and 0 new aircraft**. RX3 is less sensitive and the coherent pair already catches ~everything, so RX3 adds essentially nothing even as an incoherent diversity branch. Confirms RX3 is not useful with this setup for AoA (prior result) OR for recovery.

## Transponder RF biometric: aircraft re-identified by carrier-offset fingerprint (VERIFIED)

`scripts/adsb_reid.py`. Each transponder sits at a fixed hardware-specific carrier offset (crystal tolerance). Per-aircraft median offset is a stable, discriminating fingerprint. BLIND split-half re-identification (gallery = first-half median offset, probe = second-half, nearest-offset match): **gallery vs probe r = 0.99 (temporally rock-stable); top-1 re-ID 43-45% at 1/68 chance (~30x, permutation z=28).** The fingerprint is near-1-D (offset dominates), so it is excellent only for the ~13% with large distinctive offsets (a44238 ~+196 kHz, ac2173 +169 kHz, etc. -> 100% unique); the majority within +-15 kHz of nominal collide. `figures/transponder_reid.png`. Single-session (repeatability within one pass, not cross-day persistence). This turns the earlier "173 aircraft have different carrier offsets" into a usable RF biometric.

## Berserk mining run: honest scorecard (what survived adversarial verification)

Fanned out 6 creative analyses on a 10381-msg cache (carrier full/halves, inter-antenna phase, coherence, amplitude, ADS-B fields), then INDEPENDENTLY re-verified every headline. Two agent "VERIFIED" claims did NOT replicate under clean checks:
- **Interferometric angular velocity** (phase-rate vs ADS-B angular motion): agent claimed r=0.967; clean non-circular check (measured phase-rate vs predicted phase-rate from the FIXED self-cal baseline) gives **r=0.42** (+5 sigma over shuffle null). Real but MODERATE; the agent inflated it by fitting the baseline to the phase it was testing (circular). Slope 1.24 hints the true baseline is ~15% longer than the position-based self-cal (phase-fit ~14.2 lambda vs self-cal ~12 lambda).
- **Fleet-common receiver-clock drift**: agent claimed -398 Hz, z=-7.5; clean time-scramble check gives **-178 Hz, z=-0.8 (NOT significant)**. Does not hold.

VERIFIED-by-me wins: the transponder biometric (above) and the Doppler speed gun (`adsb_doppler.py`). PROMISING: radial acceleration from Doppler curvature works for the ~2 highest-SNR aircraft (UAL2031 measured 2.96 vs ADS-B 3.39 m/s2, corr 0.96) but not as a maneuver detector. NEGATIVES: intra-burst chirp (ch2-ch1) is an artifact not a fingerprint (ch2 noise-dominated; chirp ~= -offset); the carrier-state Kalman (offset/Doppler/rate) reduces to a robust constant tracker (Doppler is sub-per-burst-noise, 3x better carrier prediction comes purely from offset learning, not the Doppler states).

## BLIND operation (no ADS-B): exhaustively ruled OUT for this 2-element / 12-lambda rig

Tried four blind approaches, all FAIL: (1) full trajectory from phase+Doppler+straight-line -> path RMSE 40-56 km (= the range); (2) flyby fit (speed+miss from Doppler shape) -> degenerate; (3) blind speed from Doppler plateau -> 1203% error (collision outliers in the per-message carrier); (4) blind speed with robust blind outlier cleaning -> still 217%. Root causes are fundamental: no absolute bearing (23-fold 12-lambda aliasing), the per-message carrier is collision-corrupted without an ADS-B gate to clean it, and most passes never reach the Doppler plateau. CONCLUSION: the coherent 2-antenna rig can MEASURE and CROSS-CHECK against ADS-B (speed gun, biometric, AoA, accel) but CANNOT operate blind. Moving this wall needs hardware (shorter baseline or a true coherent 3rd channel), not more processing.

## Soft-bit ADS-B decoder: coherent MRC + LLR-guided CRC repair (weak-signal recovery)

`scripts/adsb_softdecode.py`, figure `figures/soft_decode_snr.png`. Status: VERIFIED
(controlled sweep, ground-truth bits).

Built a soft-bit demodulator we control (resample 2.4->12 MHz, 4-pulse preamble fine-lock,
per-bit half-chip energies -> hard bit + LLR). Validated to reproduce dump1090's hard
decodes at 95-98% exact-hex on clean DF17 bursts (so the soft bits sit on a correct demod).

Rather than count un-verifiable "extra" frames from real noise (the common trap: a frame
nothing else decodes has no ground truth, so a "recovery" may be a false repair), ran a
CONTROLLED sweep: take 200 clean DF17 bursts whose true bits are known, inject calibrated
complex-Gaussian noise to a target SNR, and measure recovery AND repair correctness.

Results below CORRECTED after adversarial verification (4 independent skeptics re-ran on
different windows/seeds; see "Adversarial verification" note at end of this entry).

Total sensitivity gain single-ch -> MRC+repair: ~4.5-5.0 dB, ROBUST across windows/seeds
(4.51 +/- 0.24 dB over 12 seeds; 4.7-5.0 dB across 3 windows). The per-component split is
window/seed-dependent and was originally quoted from the single most favorable window+seed
(+2.7/+2.1/+2.3). Honest multi-seed means +/- sd:
  - coherent MRC vs single ch:  +2.3 +/- 0.3 dB
  - coherent MRC vs diversity:  +1.7 +/- 0.3 dB (window-dependent, 1.1-2.1; shrinks as rx2 weakens)
  - LLR-guided CRC repair:      +2.2 +/- 0.3 dB on top of MRC
  - NOT "matches ~3 dB theory": the RAW coherent-combine gain is only ~1.3 dB here because
    rx2 is 2.5 dB weaker than rx1 (median pulse-power ratio -2.54 dB). With balanced channels
    the combine gives ~3 dB (equal-power copy +2.8 raw / +2.9 decode; rebalanced rx2 +3.1).
  - FALSE-REPAIR RATE near-zero but NOT identically 0: 0.000 at seed 0 (all windows), worst
    cell 0.005 (1 wrong-but-CRC-valid repair in 200) across 12 seeds (~3e-5/burst). Restricting
    flips to low-confidence bits is what keeps it near 0.

Honest limits: the ABSOLUTE SNR axis reflects this simple energy-integrator reference demod
(a few dB less sensitive than dump1090's tuned demod) -- the dB GAPS between methods are the
robust result, not the thresholds, and the 50% gap is not a constant scalar (the waterfalls
are not parallel). MRC gain assumes independent per-channel thermal noise (combining gain, not
interference nulling). Preamble locations are seeded from known bursts, so this isolates
BIT-level recovery; standalone weak-preamble detection is a separate axis not measured here.

## Track-gated repair: gating aggressive soft-repair on decoded aircraft state

Figure `figures/track_gated_repair.png`. Status: VERIFIED (adversarially), with the nuance below.

Two gates on the soft repair: (1) ICAO-in-active-set -- the repaired aircraft ID must be one
we are actually hearing; (2) position-continuity -- if the repaired frame is a position message,
its CPR-decoded position (with a leakage-safe reference predicted from track points >=5 s away,
never the test frame) must fall within ~10 km of where the track predicts. Aggressive repair =
flips over ALL bits up to weight 3, via fast syndrome decoding (CRC is linear over GF(2):
precompute the 112 per-bit syndromes, a flip set passes CRC iff its syndrome XOR equals the
received syndrome; verified 0/2976 pair violations).

Findings (honest, post-verification):
- Aggressive repair recovers +0.15-0.21 more weak frames than conservative repair, at mid-SNR,
  REPLICATED on a second non-overlapping window.
- SURPRISE (genuine): in pure noise the 24-bit CRC is already almost perfectly self-protecting --
  even blind pair-repair over all 112 bits gives ~0 false repairs on real weak frames. So the
  gate adds nothing in the noise-repair regime; CRC-restricted soft repair is inherently safe.
- The gate's real job is PHANTOM REJECTION under aggressive detection. Running aggressive repair
  on ~39k sub-threshold ("quiet") segments produced 21 CRC-valid DF17. Honest classification:
  19/21 are noise phantoms (random ICAO, flips>=1) -- the ICAO-in-active gate rejects all 19.
  The 2 survivors are NOT phantoms: they are REAL weak messages dump1090 missed --
    * a1f595: tc19 velocity, flips=0 (straight CRC pass, no repair needed), 308 kt, trk 157.5,
      and dump1090 heard this aircraft 0 times in the window -> a genuine deep recovery of
      traffic the standard decoder never saw (recovered twice ~5.8 s apart with consistent
      velocity, per the verifier).
    * ad2517: tc19 velocity, flips=0, 165 kt; dump1090 saw this ICAO in 75 frames elsewhere
      -> a real frame lost to a momentary fade.
  So the ICAO gate SEPARATES noise phantoms from real sub-threshold recoveries.

Honest caveats (the original "phantoms 16->1->0, 100% rejected" claim was wrong and is retracted):
- The earlier "pure noise" framing was wrong -- the quiet-segment set is contaminated with real
  weak messages dump1090 missed; the lone "survivor" was mislabeled a phantom when it is the signal.
- Rejection is ~99.99%, NOT 100%: the full ICAO+position gate leaks ~1 noise-born phantom per
  ~10^5 segments (seed-dependent; "100%" was a seed-specific realization).
- The strict ICAO gate FALSE-REJECTS real recoveries of aircraft not otherwise heard (e.g.
  a1f595) -- it trades novel-aircraft recoveries for phantom safety. A looser gate (plausible
  decode + self-consistency) would keep them but needs its own false-alarm budget.
- The position gate "rejecting" the velocity survivor was a technicality (velocity frames carry
  no CPR position), not phantom detection.

## Adversarial verification (workflow, 4 independent skeptics, re-ran on different windows/seeds)

- Leakage gate: CAVEAT -> the position gate is genuinely non-circular (predicted-ref vs true-pos
  gap grows with the exclusion window and is never 0; results invariant for exclusion 5/10/20 s).
  Fixed a minor wording blemish by using exclusion >=5 s.
- Phantom claim: REFUTED -> drove the correction above (survivors are real recoveries, not phantoms).
- Replication: CAVEAT -> recovery advantage + near-zero gated false-repair replicate; the clean
  "->0" phantom endpoint does not (residual ~1/10^5 leak).
- MRC/soft-decode: CAVEAT -> drove the per-component/false-repair corrections above.

## Standalone weak-frame detector + coherent-MRC recovery (honest, fair-baseline)

`scripts/adsb_weakframe.py`, figure `figures/weak_frame_recovery.png`. Status: VERIFIED, with a
retraction (see below).

Independent preamble detector (matched filter on |rx1|+|rx2| for the 4-pulse ADS-B preamble;
93% recall of dump1090's own preambles, fires ~34x more = weak/noise candidates the CRC filters).
At each candidate, coherent MRC (co-phase rx2 onto rx1, sum) + soft-demod with NO repair
(flips=0). A flips=0 CRC-valid DF17 is near-certainly real (random CRC pass 2^-24 ~ 6e-8;
expected phantoms over ~1.5e5 candidates = 0.0003).

Scored against the FAIREST dump1090 baseline (both channels, 2-bit correction, unioned):
  flips=0 DF17 recovered that dump1090 does NOT decode:
    vs default rx1 only ........ 1382   <- INFLATED by a weak single-channel baseline
    vs --fix-2bit rx1 only .....  992
    vs --fix-2bit rx1 UNION rx2    196   <- HONEST number (fair 2-channel diversity baseline)
  181/196 are multi-frame self-corroborating across 53 aircraft; aircraft dump1090 never heard
  on either channel = 0.

So: coherent MRC recovers ~196 real messages beyond the best 2-channel dump1090 config -- a
modest, real, demod-independent COHERENCE gain (consistent with the soft-decoder SNR sweep),
not thousands.

RETRACTION: an earlier excited claim of "~1382 messages and 14 aircraft dump1090 never heard"
was a weak-baseline artifact (dump1090 default, single channel rx1). Against the fair baseline
the recovery is 196 and the novel-aircraft count is 0 -- e.g. a1f595 (whose 68 recovered
velocity frames form a physically coherent track, 325+/-14 kt / 157.9+/-0.9 deg / ~12.8 kft,
confirming the recoveries are real signal) IS heard by dump1090 on rx2/2-bit; it was never
novel. Lesson (again): quote results against the strongest baseline, not the most flattering.

Limits: flips=0 counts only messages the MRC demod gets outright (no repair) -- a lower bound;
the detector's own noise false-alarm rate is not converted to a phantom-per-second figure; the
comparison is coherent-2ch (ours) vs incoherent-2ch (dump1090 union), which is the intended point.

---

## Collision / weak-signal / detection ablations — systematic closeout (2026-12-23)

Ground-truthed, controlled closeout of the collision / weak-signal recovery line (the scripts the
README references). Each result is from a fresh run on Dec-14 `rx1`/`rx2`; synthetic-sweep cells inject
calibrated noise onto clean DF17 bursts with KNOWN bits (false CRC-pass tracked), real-data cells score
against the fair 2-channel dump1090 `--fix-2bit` baseline with a seeded-ICAO gate (chance ~2^-48) and a
shuffled-fingerprint false-discovery control.

**1. Demod × combining ablation (`scripts/adsb_ablation.py`). Status: VERIFIED.**
Four cells (single/MRC × noncoherent/coherent), ground-truth SNR sweep, 120 refs. 50%-recovery SNR:
single-NC 12.18, single-coherent 11.22, MRC+NC 9.09, MRC+coherent 8.65 dB. Gains: coherent-over-NC
(single) **+0.95 dB**, spatial-MRC-over-single (NC) **+3.09 dB**, full stack single-NC → MRC-coherent
**+3.52 dB**. Temporal-coherent demod and spatial MRC are **partly complementary, not additive**:
predicted (coherent)+(spatial) = +4.04 dB vs measured +3.52 dB. At 9 dB SNR, cell-4 recovers 9 bursts
NONE of cells 1–3 get; coherent adds +11 unique over spatial-only; spatial-only vs temporal-only =
41 vs 4 (spatial MRC is the dominant lever, coherent adds a modest complementary set). Coherent demod
costs ~8 ms/burst vs 0.4 ms NC; the MRC combine is ~free (+0.02 ms). 0 false CRC-pass in all cells.
`figures/ablation_coherent_spatial.png`.

**2. Collision ablation — victim under interferer (`scripts/adsb_collision.py`). Status: VERIFIED
(genie-aided upper bound).** The sharp test: for a co-channel COLLISION (not thermal noise) the spatial
tool is NULLING, not MRC. Two real aircraft overlaid at controlled ISR; decode the (known-bit) victim.
At ISR +9 dB (victim weaker): single-NC 0/120, single-coherent 0/120, NULL+NC 8/120, NULL+coherent
10/120, MRC+NC 1/120. So MRC does NOT defeat a co-channel interferer (as predicted), temporal coherent
demod adds ~nothing for collisions (temporal-only vs spatial-null: 0 unique vs 8), and **spatial
nulling is the only tool that recovers the victim** (null+coherent marginally best). Null weight is the
interferer's genie-true 2-channel signature (upper bound; blind estimation is worse — stated). False
CRC-pass: single-NC 435, MRC-NC 304 (no interference defense), null cells 0. `figures/collision_ablation.png`.

**3. Decision-directed 2-channel SIC vs the blind-nulling wall (`scripts/adsb_sic2chan.py`). Status:
VERIFIED (positive control).** The collision ablation localized the limiter to BLIND nulling. Once the
dominant decodes we know its bits, so reconstruct its waveform and cancel it on BOTH channels (SIC),
leaving the victim on both channels for MRC. Synthetic masked victim, 58 refs, at ISR 0 dB:
blind-null **0**, genie-null (true signature, upper bound) **34**, SIC-scalar 14, **SIC-FIR 17**,
SIC-block 7, perfect-cancel 57. So decision-directed SIC-FIR **beats the blind-nulling wall** (17 vs ~0),
approaching the genie-null bound, with perfect-cancel (57/58) showing the ceiling. `figures/sic_2channel.png`.

**4. Carrier-prediction front-end (`scripts/adsb_carriertrack.py`). Status: VERIFIED (held-out,
leakage-safe).** 8349 DF17 in 120 s, 7925 clean aligned, 53 aircraft with ≥12 clean frames. Leave-one-out
held-out carrier-prediction |error| (median / 95th): static 120/660, causal 103/711, bidirectional
**84**/689, doppler 95/580 Hz. The clean-frame carrier floor is ~120 Hz; a bidirectional (or
Doppler-aware) predictor improves on static by **+36 Hz** (resp. +25 Hz), recovering part of the
Doppler/drift component. This is the stable-fingerprint front-end that seeds predicted-frequency
detection. `figures/carrier_tracking.png`.

**5. Fingerprint-aided detection (`scripts/adsb_fpdetect.py`). Status: VERIFIED (detection only).**
CFAR-fair comparison (blind max-over-400-bins vs fingerprint single-known-bin, both calibrated to the
same Pfa=1e-3 on noise-only). Fingerprint detection gives **+3.1 dB** at the 50% threshold (it recovers
the blind detector's CFAR search loss). In a co-temporal masking test (interferer +10 dB, full overlap)
the blind single-peak detector finds the masked victim 0% of the time at 40–280 kHz carrier separation,
while a fingerprint-seeded detector finds it ~99–100%. HONEST SCOPE: this is DETECTION only — "fp
det+decode" stays ~0 until +8 dB and reaches only 0.68 at +12 dB, i.e. the fingerprint FLAGS masked
frames but decoding an interferer-dominated victim still needs spatial nulling (consistent with #2/#3).
`figures/fingerprint_detection.png`.

**6. Full multipass recovery on real data (`scripts/adsb_multipass.py`). Status: NEGATIVE (real data;
positive control confirms the mechanism).** The full pipeline fingerprint → predicted carrier →
masked-signal detection → spatial null → coherent demod, scored to the strict seeded-gate standard.
Positive control reproduces (ISR 0: blind-null 0/58, genie-null 34/58). On the REAL Dec-14 capture:
207 candidates with a dominant flips=0 decode, 52843 masked opportunities (12 decoded some valid DF17);
**M3 fingerprint+null masked recoveries NEW vs baseline = 0** (shuffled-fingerprint control 0; search-tier
E[FP] ~9e-10), blind-MRC (M1) NEW = 1. So the genie-aided masked recovery does NOT translate to real
data: blind nulling (signature estimated from the collided burst) fails. `figures/multipass_recovery.png`.

**7. Decision-directed SIC on real data (`scripts/adsb_mp_sic.py`). Status: NEGATIVE (real-data payoff).**
SIC-FIR beat blind-nulling in the synthetic control (#3), so the real-data test: at each dump1090-decoded
strong burst, reconstruct+cancel it on both channels with a per-channel FIR, MRC the residual, search
each active aircraft's predicted carrier for a masked victim (seeded gate, not-in-baseline). Result:
110750 masked opportunities (3 decoded any valid DF17), **SIC-FIR masked recoveries NEW vs baseline = 0**
(shuffled-fingerprint control 0). So despite beating the blind-nulling wall in simulation, decision-directed
SIC recovers **no genuinely-new** masked DF17 on the real dense capture — dump1090's own capture effect
already decodes through most collisions, and real blind cancellation falls short of the genie bound.

**8. Dropout-tail gap-fill (`scripts/adsb_gapfill.py`). Status: VERIFIED (small, aircraft-specific).**
The one place frame recovery adds real information: an INTERIOR gap = an aircraft decoded by the
baseline BEFORE and AFTER a long silence (in range the whole time, just undecoded — not superseded by
redundancy). Baseline 19613 DF17 / 127 aircraft; probing the top 12 interior gaps (> 30 s), a
carrier-pruned weak search at each aircraft's fingerprint (from ~9000 carrier-pruned candidates)
recovers **53 flips=0 DF17 (seeded ICAO, not in baseline; shuffled-carrier control 0)**. The recoveries
concentrate in one strong, stable-carrier aircraft (a0b659, −28 kHz ± 2 kHz: 52 of 53 across two gaps,
25 position-continuous). This WORKS where masked recovery (#6/#7) fails because gap frames are FADED,
not masked by a stronger co-channel signal — a weak-signal search, not a collision problem.
`figures/dropout_tail_fill.png`.

**Arc conclusion.** The bankable collision / weak-signal gains are the **complex-weight spatial
separation** (`adsb_separation.py`, +16 dB / 1.56×) and **coherent MRC** (`adsb_softdecode.py` /
`adsb_weakframe.py`, ~4.5–5 dB / +196 real DF17). Deeper MASKED-victim recovery — fingerprint-guided
detection, blind nulling, decision-directed SIC — is real and understood in controlled/genie-aided
settings (#1–#5) but adds **0 new messages on real data** (#6–#7): the limiter is blind co-channel
signature estimation at this baseline/rate, not detection or demod. The one real-data positive is the
DROPOUT-TAIL (#8): during an aircraft's own coverage gap its FADED (not masked) frames are recoverable
(53 validated). Detection and demod axes are partly complementary (#1); for collisions specifically,
spatial nulling is the only lever (#2).
