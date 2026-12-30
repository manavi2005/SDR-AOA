# Discoveries — physical information from a coherent receiver

*Working notes, local/uncommitted. Everything below is derived from the two
coherent two-channel 1090 MHz recordings (Dec-8 and Dec-14, Chicago). Each item
is tagged with how strongly it is supported. Nothing here is simulated unless it
says so.*

## The mission this serves

The project's thesis is **GPS-free geometry and localization from
coherent RF** — and, more broadly, *how much physical information a
two-channel SDR can pull out of signals it was never meant to measure*. These
recordings were taken only to decode ADS-B; the findings below show the same raw
IQ also carries the Earth's curvature, the winds aloft, the airspace structure,
the array's own geometry, and a per-transmitter identity. The ones that feed the
localization thesis directly are the **blind baseline** (the array measuring its
own size) and the **closest-approach receiver fix** (receiver position from
aircraft geometry) — both discussed with their honest limits.

## The Discoveries lab (interactive, in the Studio)

`tools/sdr_studio` → **Discoveries** tab. Twelve views, all MEASURED, each with its
caveat shown in-panel:

| View | What it shows | Status |
|---|---|---|
| Earth's curvature | Every detection sits under the line-of-sight radio horizon; farthest 428 km at 37,000 ft; **0%** of 20,577 detections beyond the k=4/3 horizon | measured |
| Jet stream | Ground-speed-vs-heading sinusoid → **~55–75 kt wind FROM the WSW** at cruise, TAS ~440 kt (R²=0.73) | measured |
| Airspace shape | Traffic rose recovering the W/SW airport corridors and the empty Lake-Michigan sector; airport bearings ORD ≈297°, MDW ≈219°, DPA ≈273° | measured |
| Invisible floors | Cruise altitudes snap to 1000-ft flight levels (**83%**); FAA hemispheric rule (E→odd, W→even) obeyed **77%** | measured |
| Blind baseline | The 3.3 m antenna spacing recovered from phase **slope** (3.87 m, +17%) without resolving the 12λ ambiguity | measured |
| Second baseline | Live ridge-collapse: a perpendicular 2nd baseline tightens the weak localization axis ~4.5× (dec14) / ~2.9× (dec8) | measured + sim |
| RF fingerprints | Per-transponder crystal offsets span 223.7 kHz; 10/50 aircraft uniquely identifiable by frequency alone | measured |
| Self-report | Decoded NACp/NIC/SIL/version: **86/86 assert SIL 3**, 99% claim ≤30 m — unanimous, maximal, and unauthenticated | measured |
| Spoof detector | Coherent-AoA position-spoof detection, AUC 0.898; catches what a single-antenna receiver can't | measured + sim |
| Integrity monitor | Fused AoA + crystal spoof score, AUC 0.976 — each check covers the other's blind spot | measured + sim |
| Threat model | Attack class × defense layer matrix: self-report 0%, physical layers catch 4/5 classes, one honest residual; + Doppler as a measured null | measured + sim |
| Attack walkthrough | Guided 5-step tour on one decision plane: legit → naive → on-bearing range → crystal-clone (defense thins) → the residual; each step shows AUC *and* det@5%FA per layer | measured + sim |

Reproduce the data behind it: `python3 scripts/fit_and_fix.py` (geometry +
self-cal) then `python3 scripts/make_discoveries.py` → `static/data/discoveries.json`.
Durable board: `scripts/make_board.py` → `wow/discoveries_board.png`.

## Wave-2 discovery swarm — verified findings

12 hypotheses, each adversarially re-derived by an independent verifier.

### Confirmed (CONFIRMED by the verifier, real data)

- **Clocking a ground radar from a window — passive radar-infrastructure sensing.**
  A rotating Secondary Surveillance Radar lights up each aircraft once per antenna
  turn, triggering a burst of *elicited* Mode S replies (DF11 all-call, DF4/5/20/21
  surveillance/Comm). Stacking the autocorrelation of only the elicited reply times
  (autonomous ADS-B squitter excluded), across 131 aircraft, produces a sharp peak at
  **4.61 s with a clean harmonic comb (1×/2×/3×)**; the stacked periodogram shows **one
  line at 0.217 Hz = 13.0 RPM**, ×21 above the noise floor. We are measuring the
  **rotation period of an ATC surveillance radar** purely from the rhythm of the
  replies it provokes — passive, single-channel, 1090 MHz. 13.0 RPM is consistent with
  a terminal-area (ASR-class) radar (nominal ~12–15 RPM). *Validation:* time-shuffle
  null collapses to r≈0 (**z ≈ 290–360σ**, seed-dependent); split-half jackknife gives
  4.60 s on each independent half; and **89% of 123 aircraft independently report the
  same period** within ±0.3 s. *Honest caveats:* (i) autonomous DF17 squitter shows a
  **weaker (r≈0.16), offset** bump at ~5 s — a mild receiver channel-occupancy coupling
  to the same sweep, not the aircraft — so it is used only as a control and excluded
  from the measurement; (ii) only **one** rotating radar is separable here (no en-route
  ARSR line); (iii) **no novel mechanism is claimed** — that reply rates carry the
  interrogation rhythm is known to the Mode S community; the contribution is the clean,
  rigorously-validated extraction and a specific rotation rate from our own capture,
  adding *passive sensing of ground infrastructure* to the physical-information thesis.
  Script `scripts/adsb_radar_rotation.py`; data `static/data/radar_rotation.json`;
  figure `wow/radar_rotation.png`. *New; the standout of this pass.*
- **Per-aircraft measured beamforming — and why the second antenna barely helps.**
  Each aircraft's own 2-channel delay-and-sum response is now measured from its raw IQ
  bursts (not geometry) and shown live in the Explorer (cyan fan + polar; distinct from
  the geometric cone). Validated: a synthetic phase-injection control recovers the
  injected phase to **0.39°** and the ideal **+3.0 dB** combine (measured +2.9); fresh
  IQ extraction reproduces the stored per-aircraft phase to **~7° median**. The honest
  result: the measured **coherent combining gain is modest and imbalance-limited** —
  balanced aircraft get **+1.3 dB (Dec-8) / +1.82 dB (Dec-14)**, fleet p90 **+1.65/+1.89 dB**
  (consistent with the banked +17%/+61%), and `corr(gain, |imbalance|) = −0.92/−0.94`:
  the ~5 dB inter-channel amplitude imbalance is what caps equal-weight delay-and-sum
  (SNR-weighted MRC recovers more). All 12λ alias peaks are preserved, never collapsed to
  one cone, and the ADS-B position is never used to pick a peak. See `BEAMFORMING.md`;
  script `scripts/adsb_beam_response.py`; data `static/data/beam_<rec>.json`. *New.*
- **Passive radiosonde — the jet stream.** Ground speed vs heading at cruise fits
  a single sinusoid: wind **~66 kt FROM 228° (WSW)** at FL300–380, TAS ~435 kt,
  R²=0.66 (verifier's independent cut; the lab's own cut gives ~54–75 kt FROM
  WSW). Blind to the receiver position (wind is translation-invariant — uses only
  decoded lat/lon/t/alt). *New; genuinely surprising; the headline.*
- **Speed of light from aircraft Doppler.** Per-aircraft, high-coherence
  (coh≥0.90) carrier offset vs radial velocity gives slope **−4.08 Hz/(m/s)**
  (textbook −3.636 inside the 95% CI), implying **c ≈ 2.7×10⁸ m/s**. Confirmed
  with a Huber-through-origin fit; the confound (crystal offset) is removed by
  per-aircraft demeaning. *The lab's naive pooled version fails — see negatives.*
- **Aspect-angle amplitude modulation (RCS/antenna pattern).** Range-normalized
  burst power is **~2.3 dB** brighter broadside (~90–130°) than nose/tail-on,
  significant under within-aircraft shuffling (p≈0.0006). You can read an
  aircraft's orientation from its transponder amplitude. *New.*
- **Traffic rose → airport geography.** Recovers ORD ≈296.5°, MDW ≈219.0°, DPA
  ≈273.2° and the Lake-Michigan void; W/E aircraft ratio 4.5–8.2. Reproduced
  essentially exactly by the verifier.
- **Transponder crystal census.** 245.8 kHz spread (226 ppm), per-aircraft jitter
  median 4.0 kHz, ~21% frequency-isolated (~5-bit fingerprint). Confirmed. This
  is the physical-layer handle for spoof detection.

### Physical-layer spoof detection (coherent-AoA integrity)

The project's own thesis — coherent angle-of-arrival — doubles as a **defensive-security
primitive the non-coherent spoofing groups cannot build**. A ground spoofer emitting a
fake *moving* track transmits from one **fixed** location, so its measured inter-channel
phase stays put while the *claimed* ADS-B position sweeps across bearings. The detector
(`scripts/adsb_spoof_aoa.py`) scores each track by the residual of its measured phase
against the claimed-position geometry: legit tracks sit at the ~80° floor, a fixed-TX
spoof piles the whole claimed bearing-sweep on top. On real dec14 tracks vs simulated
position-spoofs: **AUC 0.898**, **64% of spoofs caught at a 10% false-alarm rate**,
improving the more bearing the fake track claims to cover. Honest limits: the ~80°
phase floor caps it, and a spoofer physically relaying from near the claimed bearing
would evade it. Live in the Studio: Discoveries → *Spoof detector*. Figure:
`wow/spoof_aoa.png`.

**Fused integrity monitor (`scripts/adsb_integrity.py`).** The AoA check (wrong
*location*) and the crystal-fingerprint check (wrong *hardware*) are complementary, so
fusing them covers attacks either one misses. Against three simulated attacker types —
position spoof (fixed TX), identity replay (right bearing, own hardware), and a
sophisticated **crystal-cloning** spoof at the wrong location — fusion reaches
**AUC 0.976**, versus AoA-only 0.749 and crystal-only 0.941: the replay trips the
crystal check (AoA blind), while the crystal-cloner slips the fingerprint but is caught
by AoA. Important caveat: the crystal check here is optimistic (same-session
enrollment); real crystals drift between sessions, which *softens the fingerprint and
makes the coherent-AoA layer more important, not less* — the one check unique to this
2-channel hardware. Live: Discoveries → *Integrity monitor*. Figure:
`wow/integrity_monitor.png`.

### Self-certified integrity — what the aircraft claims, and why it can't defend itself

Decoded the aircraft's **own navigation-integrity / accuracy fields** straight from the
ADS-B payload (`scripts/decode_navint.py`, via pyModeS on the dec14 Beast decode —
23,991 CRC-clean DF17/18 messages, 97 aircraft): **NACp** (position accuracy), **NIC**
(integrity containment radius *Rc*), **SIL** (integrity level), **NACv** (velocity
accuracy) and ADS-B **version**. These are the bits the avionics use to tell everyone how
much to trust their broadcast position.

The verdict across the fleet is **unanimous and maximal**:

| Field | What the fleet reports |
|---|---|
| ADS-B version | **86/86** run DO-260B (version 2) |
| SIL | **86/86** assert SIL 3 — P(position outside *Rc*) ≤ **10⁻⁷ / flight-hour** |
| NACp | **89/90** claim ≤30 m (54 claim ≤10 m); 1 claims ≤93 m |
| NACv | ≤10 m/s (34) or ≤3 m/s (29) |
| NIC | *Rc* ≤185 m (49) or ≤75 m (5) |

The point is the **trust asymmetry**: every aircraft self-certifies a near-perfect,
top-integrity GPS fix — and **none of it is authenticated**. A spoofer sets NACp 10 /
SIL 3 for free, so a forged message and the entire real fleet are *identical* in this
layer. That is precisely why the physical-layer checks above exist: the measured bearing
and the crystal fingerprint test a claim the aircraft makes about itself, which the
payload itself cannot. (A useful nuance also falls out: the integrity *containment* *Rc*
≤185 m is deliberately coarser than the *accuracy* EPU ≤10 m — they answer different
questions, guaranteed containment vs typical accuracy.) Live in the Studio:
Discoveries → *Self-report*. Figure: `wow/nav_integrity.png`.

### The whole security arc as one matrix — attack class × defense layer

The capstone that ties the arc together (`scripts/adsb_threatmodel.py` →
`static/data/threat_model.json`, figure `scripts/make_threatmodel_fig.py` →
`wow/threat_model.png`). Five attack classes are each **simulated against real dec-14
traffic** (real measured inter-channel phase + real enrolled crystals — only the legit
side is real data) and scored against three physical defense layers by **separability
(AUC, 0.50 = chance)** over **36 tracks**, with 95% track-bootstrap CIs. Crystal
enrollment uses a clean train/test split on the *same* coherence-filtered rows — first
half enrol, held-out second half scored — so the fingerprint number reflects real
window-to-window oscillator drift, not a fit-on-itself. Crystal-clone attacks are modeled
as *defeating* the fingerprint by assumption (the conservative, pro-attacker choice), so
their chance-level cells (†) are chance **by construction**, not a measured detector limit.

| Attack class | Self-report | Bearing | Crystal | Fused | Caught by |
|---|---|---|---|---|---|
| Naive position spoof | 0% | 0.87 [0.79–0.94] | 0.97 [0.95–0.99] | **0.99** | both |
| On-bearing range spoof (az+el preserved) | 0% | 0.50† | 0.94 [0.91–0.98] | 0.93 | crystal (bearing ≠ range) |
| Identity replay / meaconing | 0% | 0.50† | 0.94 [0.89–0.97] | 0.92 | crystal |
| Crystal-clone, wrong place | 0% | 0.88 [0.80–0.95] | 0.51† | 0.76 | bearing |
| Matched-bearing + cloned crystal | 0% | 0.50† | 0.53† | **0.51†** | **neither (residual)** |

Three honest reads come straight off the matrix:

1. **The self-report column separates nothing.** ADS-B is unauthenticated, so every
   integrity bit is a free forgery — the data layer defends nothing.
2. **The physical layers cover each other's blind spots.** A naive spoofer trips both; an
   on-bearing range lie (same azimuth *and* elevation, wrong distance) is invisible to a
   single two-channel baseline (we measure *direction*, not *range* — bearing AUC 0.50;
   altitude, which enters through elevation, is *not* invisible) but the crystal catches
   it; a crystal clone beats the fingerprint but is caught by the measured bearing. Four of
   five classes fall to the fused check.
3. **There is a residual we cannot catch**, stated plainly: an adversary who physically
   transmits from the correct bearing **and** clones the carrier offset trips *neither of
   these two single-site checks* (fused 0.51 ≈ chance) — a timing/multilateration network
   could still catch it. That is the contribution framed honestly — the physical layer does
   not make spoofing impossible; it converts a **free bit-flip** into a requirement for **real
   transmit geometry plus cloned hardware**.

**A third observable, tested and reported as a null.** The obvious next physical check is
**Doppler**: radial velocity imprints a carrier shift, and a spoofer faking a moving track
from a fixed ground point would get that shift wrong. We tested it on the *same* 36 tracks —
does the measured carrier shift (after removing each transponder's crystal bias) track the
range rate predicted from its own ADS-B trajectory? If it separated, the per-track
correlation would sit near +1. It does not: **r = −0.00 ± 0.18** (36 tracks, 2 668 messages;
pooled r = 0.036, p = 0.73). The cause is the hardware, not the protocol — the per-message
carrier jitter (~2 850 Hz) is **~9× the Doppler swing** (~320 Hz) at 2.4 MSPS, so the signal
is buried, and a faked trajectory is indistinguishable from a real one. Doppler is therefore
**left out of the matrix** rather than shown at a misleading 0.50; it is reported as a
measured non-result (a wider-band ≥5 MSPS capture would be needed to revisit it). This is the
honest complement to the four working layers — we show what we *tried* that doesn't work, not
only what does. Live: the *Threat model* view carries it as a labelled histogram below the
matrix.

The numbers stay consistent with the banked pieces (crystal AUC ≈ the integrity monitor's
0.94; naive-position bearing AUC ≈ the spoof detector's 0.90). **No novelty of the
detectors is claimed** — AoA-vs-claimed-bearing verification, carrier/crystal-offset
fingerprinting, and multi-detector fusion are all established prior art (2018–2021); the
contribution here is the *integration* and a *same-dataset, same-operating-point*
measurement on a two-channel single-baseline receiver, plus the explicitly measured
residual and the earlier Doppler null. Live: Discoveries → *Threat model*. Figure:
`wow/threat_model.png`. Adversarially verified (4-agent workflow: leakage, physics,
overclaim, novelty — all "sound-with-fixes", fixes applied).

### Blind receiver localization — the mission question, answered honestly

The verifier flagged that the earlier "28 m closest-approach fix" used the stored
`az`/`grng` fields, which are **computed from the true receiver** — so it was not
blind at all. Redone with *only* decoded aircraft lat/lon (`scripts/blind_receiver_fix.py`,
`scripts/blind_phase_loc.py`), the honest picture is:

- **Closest-approach / Doppler fixes FAIL (well-diagnosed, three ways).**
  (a) The Doppler cost landscape is **flat to <1% over ±30 km** — the receiver is
  *not identifiable* from carrier Doppler, because per-message `cf` jitter (~kHz)
  swamps the R-dependent signal. (b) Most recorded tracks are short and never pass
  their true closest approach in-window, so the "perpendicular foot" is an endpoint
  → ~30 km error **even with oracle feet** (cond 1.5). The method is structurally
  unsuited to this data.
- **Wrapped inter-channel phase localizes — but is GDOP-limited by traffic geometry.**
  The phase-match cost (`scripts/blind_phase_loc.py`, dec14, correct elevation) is a
  sharp **E–W ridge**: the **North** coordinate is pinned to a thin band (a few
  hundred metres), while **East** is a near-flat valley over ~±10 km. The true
  receiver sits on the ridge; the quick re-run lands ~250 m in North, ~5 km in East.
  The cause is that essentially all traffic lies in the **W/SW sector** (one airport
  corridor direction), so there is little angular leverage on the East axis.
  (The prior, more heavily-tuned run reported ~310 m overall; the ridge structure is
  the honest explanation of that result's anisotropy.)

**Cross-day check (`scripts/blind_phase_loc.py dec8|dec14`).** The E–W ridge is
dec14's signature (East ridge 6.0 km vs North 0.0 km — anisotropy ~60×), *not* a
universal law: dec8 does **not** ridge — its phase fit is near-noise (resultant
0.21 ≈ 101° residual, consistent with its worse 90.8° self-cal floor) and it is
uniformly poor (~1.5 km each axis, 3.6 km total). The robust common finding is only
that **both days fail at multi-km with a single baseline**; the specific weak-axis
direction is traffic/geometry-dependent.

**Would a second baseline fix it? Yes — simulated two ways.**
- *CRLB (`scripts/sim_second_baseline.py`, ambiguity-resolved lower bound on real
  dec14 geometry):* one baseline gives σ ≈ 10–12 m with 2.6× elongation; adding a
  perpendicular/E–W baseline tightens the weak axis ~1.6× (σ_East 10.6 → 5.5 m).
- *Blind landscape (`scripts/sim_dual_landscape.py`, both recordings):* the bigger
  win is ambiguity breaking. Synthesizing a perpendicular second baseline and
  recomputing the blind phase-match map, the **East ridge collapses on both days** —
  dec14 6.8 → 1.5 km (4.5×), and even the diffuse dec8 case 2.2 → ≤0.8 km (2.9×),
  making each fix roughly isotropic. This is the dominant effect the CRLB bound can't
  show (the 60× blind ridge is driven by the 12λ ambiguity, not by conditioning).
  **Live in the Studio:** Discoveries → *Second baseline* — toggle 1 ↔ 2 baselines
  and switch Dec-14/Dec-8 to watch the ridge collapse in real time.

**Mission takeaway:** GPS-free localization with this single 3.3 m baseline is capped
not by processing but by **(i)** the ~80–90° inter-channel phase floor and **(ii)**
the 12λ ambiguity amplified by poor angular diversity (traffic in one sector → a
near-flat weak axis). The lever that actually moves it is a **second, non-coplanar
baseline** (the observability lab's standing recommendation): it both tightens the
weak-axis CRLB ~1.6× and, more importantly, collapses the ambiguity ridge ~6×. More
processing on this single-baseline geometry will not. Figures: `wow/blind_phase_loc_dec14.png`,
`wow/blind_phase_loc_dec8.png`, `wow/second_baseline_crlb.png`, `wow/second_baseline_ridge.png`.

**Can software beat the floor? No — cross-validated (`scripts/adsb_calmap.py`).**
The complement to the hardware question: is the ~80–90° residual floor a *calibratable*
direction-dependent bias (urban multipath / antenna phase-centre) or irreducible noise?
Mapping the residual over (az, el) and building the directional correction on a training
set of aircraft, then applying it to a **held-out** set, recovers only **~5%**
(dec14 70.9→67.2°, dec8 90.6→85.8°). So the floor is ~95% irreducible per-message noise
(multipath scintillation + SNR + the 2.4 MSPS bandwidth); only a small stable directional
bias survives the holdout. This closes the loop: **software calibration cannot beat the
floor (~5%), a second baseline can (~4.5× on the weak axis)** — the lever is hardware.
Figure: `wow/calmap.png`.

### Honest negatives (validated)

- **Atmospheric refraction from the horizon — no.** The horizon edge recovers
  Earth curvature to ~3.5%, but it is a *one-sided lower bound* on effective
  radius; the prior "R=6146 km ⇒ sub-refraction" was a misread of a bound as a
  point estimate. No aircraft fly far enough out to enter the refraction-only
  zone, so k=1 and k=4/3 are indistinguishable here.
- **Coherence is an SNR meter, not a troposphere meter.** No isolable
  low-elevation scintillation signature once range/amplitude are controlled.
- **Antenna height from two-ray fading — no.** A positive-control injection
  proves the pipeline recovers known heights to 3 cm, but the real fade is absent
  (high rooftop mount + rough/distant reflector washes it out).
- **Blind speed from Doppler — no (as a simple recipe).** The per-message carrier
  jitter (~kHz) is ~70× the Doppler signal; speed needs the high-coherence,
  per-aircraft fit used in the speed-of-light result, not a naive per-message cut.
- **Temporal ground-bounce fringes — no.** Unresolvable from an elevated urban
  receiver.

## Data-integrity fix (found while building this)

A **feet-as-meters bug** in the stored elevation field (`el` off by a median
8.6°, affecting 20,577/20,577 messages and both recording files) was found by one
swarm agent and independently confirmed. `az`, `grng`, `rng`, `alt`, `lat/lon`,
`cf`, `dphi`, `coh`, `amp` were all fine. It has been **fixed everywhere**
(`scripts/fit_and_fix.py` recomputes geometry from lat/lon/alt + receiver).
Consequences:

- The swarm's *positive* findings use az/alt/cf/amp/lat-lon and are unaffected.
- The Discoveries **airspace** panel's earlier "skyline shadow" reading was an
  artifact of the bug and has been **dropped** (with correct elevation the
  low-angle deficit toward downtown is only ~1.5×, not a clean shadow). The
  traffic-rose finding (azimuth-based) stands.
- **The self-cal residual floor is real.** Re-fit with correct elevation, the
  inter-channel phase residual barely moved (dec14 83.7°→80.0°, dec8 92.1°→90.8°).
  The ~80–90° floor is the genuine 2-channel / 12λ / multipath limit, **not** an
  artifact — a key confirmation for the localization thesis.

## What this adds up to for the mission

A coherent pair, from a window, blindly recovers: the Earth's radius (~3.5%),
the winds aloft (jet stream, direction robust), the speed of light (c within its
CI), the airspace and airport geometry, its own 3.3 m baseline (±17% from phase
slope), and a per-aircraft RF identity. On the localization question the honest
answer is now in hand: the **blind baseline works**; **closest-approach/Doppler
receiver fixes do not** (non-identifiable / structurally unsuited); and the
**wrapped-phase receiver fix is identifiable but GDOP-limited** — North pinned to a
few hundred metres, East unobservable because the traffic sits in one sector. The
single-baseline phase floor (~80–90°) is confirmed real. The clear path forward,
exactly as the observability lab argues, is **new geometry — a second, non-coplanar
baseline** — plus angularly diverse captures; not more processing on this data.
