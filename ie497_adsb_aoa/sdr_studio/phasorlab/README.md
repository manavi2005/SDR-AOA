# PhasorLab 1090 — Milestone-1 audit + new engines

Two externally-written source documents (an architecture proposal + a wrapper prompt) proposed expanding SDR Studio into "PhasorLab 1090" (32 experiences). Both are treated as *candidate specification*, not verified requirement. This folder is the honest audit plus the genuinely-new pieces built on the **existing** stack (no rewrite, nothing committed/pushed).

## Audit artifacts
- **`CLAIM_REGISTRY.json`** (23 claims; mirrored to `static/data/claim_registry.json`, served live) — every proposed number tagged EMPIRICALLY_VERIFIED / OBSERVED / SYNTHETICALLY_VERIFIED / MODEL_DEPENDENT / HYPOTHESIS / UNVERIFIED / RETRACTED, grounded in the real caches.
- **`FEATURE_INVENTORY.md`** — E01–E32 mapped to existing code. 19/32 ALREADY or PARTIAL; 3 NEW-ENGINE; the rest need data/hardware or are questionable.
- **`INTEGRATION.md`** — stack decision (reuse vanilla-ES + stdlib; reject FastAPI/Vite/TS), shared-engine map, what's genuinely new.
- **`SCIENTIFIC_CORRECTIONS.md`** — the 11 mandatory guardrails (C-SCI-1…11) that supersede the proposal.

## Headline reconciliations (what the audit caught)
| the proposal | Reality | Status |
|---|---|---|
| 32,835 measurements | matches nothing on disk (≈31,104 eligible) | UNVERIFIED |
| ~312 aircraft | 124 (dec8) / 61 (dec14) | UNVERIFIED |
| 25,214 eligible bursts (total) | dec8 **alone**; dec14 = 5,890 | mislabelled |
| ICC 0.955 | 0.901 / 0.946 | overstated |
| 310–323 m localization | did not reproduce → sub-km (0.74–0.91 km) | RETRACTED |
| ~4 m accuracy | twin-only (~51 m at real noise) | SYNTHETIC |
| 24 cones (always) | computed per observation (23↔24 near 11.94λ) | MODEL_DEPENDENT |
| coherence 0.96, noise 0.18/0.14, ESS 137/13, amp r≈0.49, phase-rate 0.17 | **match verified work** | VERIFIED/OBSERVED |

## New pieces built (on the existing stack, verified by `node scripts/selftest.mjs` → 49/49)
1. **Dynamic ambiguity engine** — `static/js/phasorlab/ambiguity.js` + lab `static/js/labs/ambiguity.js`. Computes the admissible interferometric branches *per observation* from measured phase + baseline (not a fixed 24), classifies each constant-altitude locus (line/hyperbola), and shows every branch is phase-identical → phase alone can't disambiguate (C-SCI-1/2). Data-driven from real `dec8/dec14.json` measured phase; ADS-B position used only as ground truth. *Note: explorer.js already did dynamic azimuth aliasing; this adds the explicit phase→branch solver + conic classification.*
2. **Failure Atlas** — `static/js/labs/failureatlas.js`. Interactive gallery of 9 real negatives (blind absolute bearing, 310 m retraction, cross-session phase, group-delay null, phase-rate correction, RX3 null, Doppler-spoof null, meter-scale field claim, combining-gain ceiling), each with the killing number, the mechanism, and the fix.
3. **Measurement→Physics trace** — `static/js/labs/trace.js` + client `static/js/phasorlab/registry.js` + `static/data/traces.json`. Unfolds 8 headline numbers raw→processing→observable→estimator→uncertainty→viz, each step provenance-tagged, backed by the live claim registry (items 3 & 4).

## Deliberately NOT built (needs data/hardware; labeled, not faked)
RX3 third-receiver sync (null result), multi-band FM+ADS-B (needs FM data), top/bottom diversity (no data), meter-scale field localization, CPU/FPS benchmarks (unverified). See `FEATURE_INVENTORY.md`.

## Launch / verify
```
cd tools/sdr_studio && python3 -m sdr_studio    # http://127.0.0.1:8777
node scripts/selftest.mjs                        # 49/49
```
New labs appear under **ANALYZE → Ambiguity Cones** and **LEARN → Failure Atlas / Measurement → Physics**. Live in-browser render of the three new labs is pending (the app's browser pane throttles while the desktop window is unfocused).
