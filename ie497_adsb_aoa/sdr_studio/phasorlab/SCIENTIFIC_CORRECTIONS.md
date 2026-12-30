# PhasorLab 1090 — Mandatory Scientific Corrections

These guardrails **supersede any conflicting statement in the source proposal**. Each is tied to the component that must enforce it. Cross-referenced by `CLAIM_REGISTRY.json`.

### C-SCI-1 — Ambiguity is dynamic, not "24 cones"
A two-element interferometer measures a projection of direction onto the baseline, not a unique 3D direction. The number of admissible integer branches depends on measured phase φ, baseline length D, wavelength λ, and the admissible direction domain. **`ambiguity.js` computes branches per observation**; never hardcode 24. Constant-altitude intersections are classified by actual conic type (ellipse/parabola/hyperbola/line), not assumed hyperbolic. *(C17)*

### C-SCI-2 — A sharp peak ≠ localization
A sharp individual spatial-response peak does not establish globally accurate localization. Beamforming views must separate **angular precision** (single-lobe width) from **global ambiguity** (many equally-good branches). *(C14, C16)*

### C-SCI-3 — Beamformer family, stated assumptions
Distinguish Bartlett / MVDR / MPDR / MUSIC / phase-only. State when their maxima coincide (and that unequal channel gain / covariance-estimation error / steering mismatch break the coincidence). A 2-element array supports **one** independent null under conditions; M−1 is a degrees-of-freedom bound, **not** a guarantee of collision separation.

### C-SCI-4 — Effective sample size is estimator-dependent
~137 effective samples ≠ 137 independent aircraft; ~13 weak-axis looks ≠ 13 aircraft determine the fit. Keep distinct: actual cluster count (124/61), ICC design effect, Kish ESS, cluster-robust variance, directional Fisher info, heuristic "looks". Use aircraft-cluster bootstrap + jackknife. *(C04, C05, C06)*

### C-SCI-5 — Coherence does not identify mechanism
High coherence does not establish a direct path or accurate geometric phase. The ~1% deficit does **not** uniquely identify multipath; several mechanisms produce similar statistics. Coherent multipath is ~rank-1 narrowband, but frequency-selective delayed copies need not be strictly rank-1 over every window. *(C08, C09)*

### C-SCI-6 — Group delay: no absolute-sample-floor, no free stacking win
The sampling interval is not an absolute delay-precision floor; effective bandwidth, SNR, calibration, correlated errors, multipath set practical performance. Do **not** claim stacking 3,000 bursts removes systematic ripple or reaches 0.10 m. Test independent-error, correlated-error, and persistent-systematic-floor scaling **separately**. *(C12, C22)*

### C-SCI-7 — Localization honesty & reference leakage
Separate local Fisher info / conditional CRLB / global ambiguity / empirical error / misspecified-model bias. A conditional thermal CRLB is not an achievable field guarantee. **Aircraft positions used in calibration/init/eval are external reference information** — never imply an estimator is ADS-B-position-independent when positions were used. *(C14, C15, C16)*

### C-SCI-8 — Dynamic-observability invariances must be proven
Any claimed invariance (e.g. homothetic trajectory scaling) is validated mathematically, on abstract synthetic trajectories, not asserted. Homothetic scaling does **not** generally preserve absolute Doppler (scaling position+velocity changes radial velocity). No operational tracking of unidentified aircraft. *(C13)*

### C-SCI-9 — Scoring claims
Dawid–Sebastiani is proper for reported mean+covariance, **not** strictly proper over all distributions. A local SHA-256 receipt records a commitment but is **not** an inaccessible holdout or a cheat-proof system. Drop "cheat-proof". *(C21)*

### C-SCI-10 — Digital twin: calibration ≠ validation
Matching a target summary statistic is calibration. The twin is validated only on *additional* observables, held-out subsets, sensitivity analyses, and independent synthetic controls. Never cite "it reproduces number X" as evidence the mechanism is correct. *(C16, C20, C22)*

### C-SCI-11 — Recorded vs live
Keep the existing distinction explicit everywhere: actual recorded IQ / ADS-B-derived geometric positions / measured spatial responses / approximate camera alignment / synthetic overlays / future live hardware. **Do not claim live SDR operation has been tested** — it hasn't; no hardware in the loop.
