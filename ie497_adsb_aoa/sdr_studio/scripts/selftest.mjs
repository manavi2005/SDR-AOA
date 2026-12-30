// Automated numerical self-tests for the interactive Studio labs (spec section 14).
// Every lab that simulates a quantitative model registers limiting-case checks via
// provenance.registerSelfTest(); this runner imports every lab, runs all groups, and
// also asserts a few data invariants in metrology.json. Exits non-zero on any failure.
//
//   cd tools/sdr_studio && node scripts/selftest.mjs
//
// It runs headless (no browser): minimal document/fetch shims let the ES modules load.
import { readFileSync } from "node:fs";

globalThis.document = {
  createElement: () => ({ style: {}, classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    append() {}, appendChild() {}, addEventListener() {}, setAttribute() {}, querySelectorAll: () => [], remove() {} }),
  getElementById: () => null, querySelector: () => null, querySelectorAll: () => [],
};
globalThis.window = {};
globalThis.fetch = async () => ({ json: async () => JSON.parse(readFileSync(new URL("../static/data/metrology.json", import.meta.url), "utf8")) });

const R = new URL("../static/js/", import.meta.url).href + "/";
const prov = await import(R + "provenance.js");
const LABS = ["labs/metrology.js", "labs/infouniverse.js", "labs/detective.js",
  "labs/observatory_game.js", "labs/wavephysics.js", "labs/atlas.js", "labs/tours.js",
  "labs/ambiguity.js", "labs/failureatlas.js", "labs/trace.js", "labs/cathedral.js"];
for (const m of LABS) await import(R + m.replace("labs/", "labs/"));

let fails = 0, total = 0;
for (const g of prov.allTestGroups()) {
  const res = prov.runSelfTests(g);
  const nf = res.filter((r) => !r.pass).length;
  total += res.length; fails += nf;
  console.log(`[${g}] ${res.length - nf}/${res.length} pass`);
  for (const r of res) if (!r.pass) console.log(`   FAIL  ${r.name}  ${r.detail}`);
}

// data invariants (metrology.json sanity)
const M = JSON.parse(readFileSync(new URL("../static/data/metrology.json", import.meta.url), "utf8"));
const inv = [
  ["thermal deficit vanishes at high SNR", M.coherence.thermal_curve.v.at(-1)[1] < 1e-3],
  ["noise |rho| dec8 is well above the independence floor", M.noise_coupling.rho_dec8.v > 50 * M.noise_coupling.null_floor95.v],
  ["coherence ceiling in (0.9, 1)", M.coherence.ceiling.v > 0.9 && M.coherence.ceiling.v < 1],
  ["weak-axis looks << message count", M.observability.ess_weak.v < M.observability.n_messages.v / 100],
  ["multi-sector restores more weak looks than single-sector", M.observability.synth_multi_ess_weak.v > M.observability.ess_weak.v],
];
console.log("[metrology.json invariants]");
for (const [name, ok] of inv) { total++; if (!ok) { fails++; console.log(`   FAIL  ${name}`); } else console.log(`   ok    ${name}`); }

// data invariants (claim registry + traces consistency)
const REG = JSON.parse(readFileSync(new URL("../static/data/claim_registry.json", import.meta.url), "utf8"));
const TR = JSON.parse(readFileSync(new URL("../static/data/traces.json", import.meta.url), "utf8"));
const STATUSES = Object.keys(REG._meta.status_vocabulary);
const PROV = new Set(["real", "derived", "synthetic", "theory", "illustrative"]);
const regIds = new Set(REG.claims.map((c) => c.id));
const inv2 = [
  ["registry has >=20 claims", REG.claims.length >= 20],
  ["every claim status is in the vocabulary", REG.claims.every((c) => STATUSES.includes(c.status))],
  ["the proposal's fabricated 32,835 is flagged UNVERIFIED", (REG.claims.find((c) => c.id === "C01") || {}).status === "UNVERIFIED"],
  ["every trace.reg resolves to a registry claim", TR.traces.every((t) => regIds.has(t.reg))],
  ["every trace has a 6-stage chain", TR.traces.every((t) => t.chain.length === 6)],
  ["every chain step uses a known provenance kind", TR.traces.every((t) => t.chain.every((s) => PROV.has(s.prov)))],
  ["every trace has trust + caveat", TR.traces.every((t) => t.trust && t.caveat)],
];
console.log("[claim-registry + traces invariants]");
for (const [name, ok] of inv2) { total++; if (!ok) { fails++; console.log(`   FAIL  ${name}`); } else console.log(`   ok    ${name}`); }

// array-factor math (pure module; the 3D labs that import three are browser-verified)
const af = await import(R + "phasorlab/arrayfactor.js");
const afApprox = (a, b, t) => Math.abs(a - b) <= t;
console.log("[arrayfactor]");
for (const [name, ok] of af.arrayfactorTests(afApprox)) { total++; if (!ok) { fails++; console.log(`   FAIL  ${name}`); } else console.log(`   ok    ${name}`); }

// PhasorLab flagship engines (pure modules; their immersive labs are browser-verified)
const engApprox = (a, b, t) => Math.abs(a - b) <= t;
for (const [label, mod, fn] of [
  ["signalphys (Inside the Signal / D)", "phasorlab/signalphys.js", "signalphysTests"],
  ["infophys (Information Cosmos / E)", "phasorlab/infophys.js", "infophysTests"],
  ["cases (RF Detective / F)", "phasorlab/cases.js", "casesTests"],
]) {
  const m = await import(R + mod);
  console.log(`[${label}]`);
  for (const { name, ok } of m[fn](engApprox)) { total++; if (!ok) { fails++; console.log(`   FAIL  ${name}`); } else console.log(`   ok    ${name}`); }
}

console.log(`\n${total - fails}/${total} checks passed`);
process.exit(fails ? 1 : 0);
