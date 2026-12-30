# Quick-start — SDR Research Studio

A 5-minute tour for a researcher opening this for the first time.

## Launch
```bash
cd tools/sdr_studio && python3 -m sdr_studio
# open http://127.0.0.1:8777
```

## The shared scene
Everything is driven by one **scene** (top bar: preset, carrier, sample rate, seed).
Changing the array or the environment in any lab updates every other lab. Use
**Save** to store a named experiment, the **load…** dropdown to reopen one, and
**⇩ JSON** to export the scene for sharing.

## A worked workflow (the one the design targets)
1. **Array Designer** — start from the *ADS-B coherent pair* preset. Read the live
   geometry: 3.29 m / 12 λ, rank 1, grating lobes every ~4.8°.
2. Click **+ Add antenna**, select it, and give it a vertical offset (set *Up* to a
   few λ). Watch **measurement rank** go 1 → 2 and the gauge soften later.
3. **Multipath Simulator** — switch the preset to *ADS-B pair + north reflector*.
   Drag the azimuth slider (or press **Sweep azimuth**) and watch the **phasor**
   sum rotate and the **phase bias vs azimuth** curve move — a weak reflection
   produces a large inter-channel phase bias.
4. **Beamforming Lab** — add an interferer, compare **MVDR** vs **ZF** vs **DAS**;
   see the null depth and output SINR. Note the 2-element pair has one spatial DOF.
5. **Self-Localization** — raise the **ℓ=1 amplitude** (structured error). The
   estimate drifts far from truth while the **CRLB** stays small: a precise-looking
   fix that is systematically wrong. Run **Monte-Carlo** for the error distribution.
6. **Observability** — see the condition number explode for a collinear array and
   the weak direction load onto *baseline_scale* + *dir_phase* (the gauge). Switch to
   the *non-coplanar* preset and watch the conditioning improve.
7. **Save** the experiment and send the exported JSON to a collaborator.

## Interacting with the 3D scene
* Orbit = drag; zoom = wheel; pan = right-drag.
* Click an antenna / source / reflector to select it; drag to move it in the
  East–North plane; **Shift-drag** moves it vertically. Exact coordinates are in the
  panel.

## Tips
* All six working labs run on **synthetic** data — no recordings needed.
* Seeds are explicit (top bar) so Monte-Carlo and traffic draws are reproducible.
* `python3 tests/test_engine.py` re-runs the 14 analytical physics checks.
