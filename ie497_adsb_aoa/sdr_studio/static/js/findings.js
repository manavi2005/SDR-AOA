// Single source of truth for the project's physical constants and verified
// findings. Numeric findings live in data/metrology.json (baked reproducibly by
// scripts/make_metrology_json.py from the campaign's verified result files); this
// module loads + caches them and adds hand-authored CONTENT (the research-arc
// timeline and classification legend) that is narrative, not a drifting number.

export const SYS = {
  carrier_hz: 1090e6,
  lambda_m: 299792458.0 / 1090e6,   // 0.2750 m
  fs_hz: 2.4e6,
  baseline_m: 3.29,                  // ESTIMATED / uncertain (~3.28-3.30 m)
  baseline_lambda: 12.0,
  rx: { label: "lakefront high-rise, ~100 m AGL" }, // coords deliberately omitted from the shared app
};

let _metro = null;
export async function loadMetrology() {
  if (_metro) return _metro;
  const r = await fetch("data/metrology.json");
  _metro = await r.json();
  return _metro;
}
// convenience: pull a {v, prov, label} datum by dotted path, e.g. m("noise_coupling.rho_dec8")
export function datum(metro, path) {
  return path.split(".").reduce((o, k) => (o || {})[k], metro);
}

// classification vocabulary used across the app (spec: classify every result)
export const CLASSIFICATION = [
  { k: "verified", t: "independently verified", d: "reproduced from scratch by a separate implementation", cls: "verified" },
  { k: "preliminary", t: "preliminary", d: "measured once; not yet independently reproduced or cross-session", cls: "partial" },
  { k: "inconclusive", t: "inconclusive", d: "under-powered or confounded; CI spans the null", cls: "partial" },
  { k: "negative", t: "negative result", d: "tested and did not hold on real data (mechanism identified)", cls: "negative" },
  { k: "not_tested", t: "not yet tested", d: "proposed; needs new data or hardware", cls: "sim" },
];

// The project's research arc, honestly tagged. Negative results and corrections
// are first-class (spec section 11). `lab`/`params` optionally hand off to a live
// lab. This is narrative content, intentionally hand-authored and reviewable.
export const TIMELINE = [
  { phase: "FM / HD origins", status: "verified",
    title: "FM-band angle-of-arrival, first coherent pair",
    note: "Early 2-channel AoA on FM/HD broadcast signals established the coherent-receiver workflow." },
  { phase: "ADS-B coherent", status: "verified",
    title: "Coherent 1090 MHz reception of real traffic",
    note: "Two time-aligned channels on live ADS-B; per-burst coherence ~0.96 - the instrument is genuinely coherent." },
  { phase: "AoA", status: "verified",
    title: "Sub-degree bearing vs decoded geometry",
    note: "Inter-antenna phase vs CPR-decoded bearing agreed to ~0.17 deg on a held-out day with no refit.",
    lab: "beamforming" },
  { phase: "Localization", status: "preliminary",
    title: "Blind receiver self-localization",
    note: "Wrapped-phase fix over many known aircraft: initially reported ~310 m; does not robustly reproduce. Blind error is sub-km (~0.74-0.91 km), North-biased.",
    lab: "localization" },
  { phase: "Localization", status: "inconclusive",
    title: "Was the km error a fundamental floor?",
    note: "No. The observability budget shows it is geometry / effective-sample-size (correctable with angular diversity), an EMPIRICAL limit - not a proven wall.",
    lab: "infouniverse" },
  { phase: "Ambiguity", status: "negative",
    title: "ADS-B-free bearing from one baseline",
    note: "Resolving the 12-lambda ambiguity blind did not beat chance (6% vs 2.8%). The 2-element baseline is one null; absolute bearing stays ambiguous.",
    lab: "localization" },
  { phase: "Verification", status: "verified",
    title: "Independent verification corrected our own numbers",
    note: "A separate implementation corrected the dynamic phase-rate (r 0.54 -> 0.17, a dt-confound) and amplitude reproducibility (0.67 -> 0.49). Corrections are kept, not hidden." },
  { phase: "Reproducibility", status: "inconclusive",
    title: "Amplitude more reproducible than phase?",
    note: "Cross-session directional amplitude r ~= 0.49 (CI 0.30-0.74) vs phase ~0.11-0.25. Difference +0.32, positive in 94% of bootstraps - suggestive, not conclusive." },
  { phase: "Negative", status: "negative",
    title: "Differential group delay to size the baseline",
    note: "r ~= 0.01 (CI -0.11..+0.14) for the tested estimators at 2.4 MSPS - a negative result for these estimators/recordings, not a hardware impossibility.",
    lab: "waveform" },
  { phase: "Fresh campaign", status: "verified",
    title: "Instrument metrology: the fleet probes the receiver",
    note: "Four independently-reproduced findings - inter-channel noise coupling, fleet LO-drift reference, ~1% coherence floor, observability budget.",
    lab: "metrology" },
  { phase: "Next", status: "not_tested",
    title: "Terminated-input bench capture + angular-diversity recording",
    note: "Proposed controlled hardware experiments: settle the noise-coupling origin; a second traffic sector should move localization toward 100s of metres by geometry alone.",
    lab: "observatory_game" },
];
