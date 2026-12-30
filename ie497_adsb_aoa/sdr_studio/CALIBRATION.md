# AR camera-pose calibration — investigation & honest result

**Open question:** can the lab-window skyline photo be pose-calibrated so the
measured-RF overlay lines up with the real view, and what is the alignment error?

**Short answer:** Only partially. The receiver **location** is known exactly and the camera is
**~level** (the horizon sits at frame centre, which maps to the optical axis *independent of FOV*),
but without calibrated camera intrinsics the **pitch is only good to ~±2–3°**, and the **heading and
field-of-view cannot be reliably established** from this footage, so the azimuth alignment is
approximate (±~15–20°).
**We do not claim exact calibration.** The scientifically-exact alternative is the synthetic-sky
mode, whose skyline is computed directly from surveyed building geometry.

## What was investigated
- **Location**: the receiver is the Skybridge tower, West Loop (41.88279, −87.64671, ~100 m AGL) — known.
- **Landmark calibration (attempted, not usable here).** All tall surveyed buildings near the
  receiver are to the **E/SE**: Willis Tower (442 m, az 117°, el 18.9°), Trump (357 m, az 68°),
  Aon (340 m, az 82°), 311 S Wacker, Franklin Center, etc. (328 height-tagged buildings ≤3.5 km
  from OSM). A landmark solve against these would be strong — **but the lab camera never points at
  them.** Scanning the full 288 s video (10 frames across the clip) shows the camera is **fixed,
  facing ~WSW over the expressway corridor** the entire time; the WSW sector it looks at contains
  **zero** tall (>60 m) surveyed buildings (consistent: that's why no skyline cluster appears, and
  it matches the aircraft-traffic direction). So there are no in-view landmarks with known
  coordinates to solve heading/FOV against, and there is no camera EXIF/orientation metadata.
- **Pitch (partially constrained, NOT metrology-grade).** The horizon — where the distant city
  glow meets the cloud — is detected at **image fraction 0.50 ± 0.01** (bright-pixel onset at row
  361/720; uniform grey cloud above, city lights below). The image **centre always maps to the
  camera's optical axis regardless of FOV**, so horizon-at-centre ⇒ the camera looks **~level,
  pitch ≈ 0°** (not the +5° used before) — and this conclusion is **FOV-independent**. But the
  *precision* is limited without intrinsics: the ~±1% horizon-location error converts to degrees
  only through the (unknown) FOV, and the photo may be cropped off-centre; with roll ~1° on top,
  the honest pitch uncertainty is **~±2–3°**, not ±1°. Claiming ±1° would require a known focal
  length / FOV, which we do not have.
- **Roll.** The window-frame edge gives a ~**−1°** tilt. The projection model has no roll term, so
  this ~1° is left **uncorrected** (a known small residual).
- **Heading.** **Not determinable.** ~WSW from the corridor direction, but no landmark fixes it;
  uncertainty ±~15–20°. This is the dominant alignment error.
- **FOV.** **Not determinable.** Set to a typical phone main-camera prior (~70° horizontal);
  uncertainty ±~10°.

## Quantified alignment error (honest)
| Axis | Status | Est. error |
|---|---|---|
| Location | known (Skybridge) | — |
| Pitch (elevation) | horizon at frame centre → ~level (FOV-independent direction) | ~±2–3° (no intrinsics) |
| Roll | measured, not corrected | ~1° |
| Heading (azimuth) | **not determinable** (no landmarks) | **±~15–20°** |
| Field of view | assumed phone prior | ±~10° |

So **elevation alignment is ~level (±2–3°, FOV-independent direction but un-calibrated scale)**;
**azimuth alignment is approximate** because heading and FOV can't be pinned. In the Lab View the AR overlay is therefore labeled **"approximate pose
(horizon-calibrated pitch; heading/FOV approximate)"**, and the az/el/FOV sliders let the user
nudge it by eye. For exact geometry, use the **synthetic-sky** mode (skyline from OSM building
heights/distances — no photo pose needed).

## What would make it exact
Either (a) a lab photo/video that includes ≥2–3 of the E/SE supertall landmarks (then solve
heading+FOV+pitch+roll by least squares against their known az/el — straightforward, ~sub-degree),
or (b) camera EXIF with focal length + a compass heading at capture. Neither is available in the
current WSW footage.

*Method scripts/outputs are in this session's analysis; the AR frame is `static/data/labview_ar.jpg`.
No fabricated calibration is asserted.*
