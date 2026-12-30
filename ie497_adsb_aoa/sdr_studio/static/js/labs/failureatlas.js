// Failure Atlas (follow-up) — an interactive gallery of this project's
// REAL negative results and known failure modes, each with the number that
// killed it, the mechanism, and what would actually fix it. Teaching/debugging
// tool, not decoration. Static-safe: all content is hand-authored from verified
// findings + CLAIM_REGISTRY; cross-referenced by registry id.
import { el, clear, metric, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, COL } from "../plot.js";
import { provChip, registerSelfTest } from "../provenance.js";

// status uses the shared CLASSIFICATION vocabulary (findings.js): verified /
// preliminary / inconclusive / negative / not_tested.
const CLSCSS = { verified: "verified", preliminary: "partial", inconclusive: "partial", negative: "negative", not_tested: "sim", retracted: "negative", corrected: "partial" };

const FAILURES = [
  { id: "absbearing", reg: "C-SCI-2", status: "negative", title: "Blind absolute bearing from one 12λ baseline",
    num: "6% vs 2.8% chance", lab: "ambiguity",
    why: "A single baseline measures one projection of direction. The wrapped phase is consistent with ~24 branches; every branch reproduces the measured phase, so phase alone can't choose. Blind branch-picking barely beat random.",
    fix: "A second non-collinear baseline, kinematics over a track, or the amplitude pattern — none free on 2 channels.",
    bars: { labels: ["achieved", "chance"], vals: [6, 2.8], unit: "% correct", good: 0 } },
  { id: "loc310", reg: "C15", status: "retracted", title: "310–323 m receiver localization",
    num: "did not reproduce → sub-km", lab: "localization",
    why: "The early figure came from a favorable protocol (initialization/weighting/window, in-sample evaluation). Under a robust blind protocol the error is sub-km and North-biased. Not silently replaced — both are on the record.",
    fix: "Balanced per-aircraft weighting is the lever; angular diversity is the real fix.",
    bars: { labels: ["claimed", "robust blind"], vals: [0.32, 0.82], unit: "km error", good: 0 } },
  { id: "phasecross", reg: "C10/C11", status: "negative", title: "Cross-session phase reproducibility",
    num: "phase r≈0.11–0.20 (amp r≈0.49)", lab: "metrology",
    why: "Per-session multipath phase does not repeat across sessions; a common-gauge calibration model does NOT restore it (held-out Δ≈0). Amplitude is more reproducible but still aggregate-only.",
    fix: "Per-session self-calibration; never assume phase maps transfer between recordings.",
    bars: { labels: ["amplitude", "phase"], vals: [0.49, 0.15], unit: "cross-session r", good: 1 } },
  { id: "groupdelay", reg: "C12", status: "negative", title: "Differential group delay → baseline length",
    num: "R² ≈ 0.012", lab: "waveform",
    why: "Passband phase ripple + per-aircraft CFO + local multipath swamp the geometric delay for the tested estimators at 2.4 MSPS. This is a null for THESE estimators/recordings — not a fundamental hardware impossibility.",
    fix: "More effective bandwidth, a calibrated passband, and independent/correlated/systematic stacking tested separately." },
  { id: "phaserate", reg: "C13", status: "corrected", title: "Dynamic phase-rate 'recovery'",
    num: "0.54 → 0.17 (dt-confound removed)", lab: "localization",
    why: "The raw 0.54 correlation was inflated by variable Δt windows and corridor drift. Standardized, it is ~0.17 — it recovers the relative bearing-RATE shape for high-dynamic aircraft only; magnitude and absolute bearing are not recovered. Do not read 0.17 as '17% of the rate'.",
    fix: "Standardize Δt and corridor-center; treat the result as relative-rate structure, nothing more." },
  { id: "rx3", reg: "E22", status: "negative", title: "Third receiver (RX3) software sync", hw: true,
    num: "null — not lockable in software",
    why: "The independent-clock RTL-SDR could not be phase-locked across bursts in software on our data. A genuine negative; do not portray RX3 fusion as solved.",
    fix: "Hardware-coherent capture (shared clock / cal noise source), not a software fit." },
  { id: "dopplerspoof", reg: "threat-model", status: "negative", title: "Doppler as a spoof-detection cue",
    num: "r ≈ −0.00; jitter 9× the swing",
    why: "Per-message carrier jitter (~2850 Hz) is ~9× the Doppler swing (~320 Hz) at 2.4 MSPS, so radial-velocity consistency is buried. Reported as a measured non-result, left OUT of the threat matrix rather than shown at a misleading 0.5.",
    fix: "≥5 MSPS to lift the Doppler swing above the carrier jitter.",
    bars: { labels: ["carrier jitter", "Doppler swing"], vals: [2850, 320], unit: "Hz", good: -1 } },
  { id: "meterfield", reg: "C16", status: "inconclusive", title: "Meter-scale field localization",
    num: "~4 m is twin-only (~51 m at real noise)",
    why: "The ~4 m figure is a digital twin at low synthetic noise; at the real ~90° phase noise the same twin gives ~51 m, and the field result is sub-km. A conditional thermal CRLB is not an achievable field guarantee; the real naive in-sample ~10.9 m is not held-out.",
    fix: "Angular diversity + a real multi-sector geometry (synth shows ~55 weak looks vs ~13)." },
  { id: "noisecoupling", reg: "C09", status: "inconclusive", title: "Coherent combining-gain ceiling",
    num: "~15–18 dB inter-channel isolation",
    why: "The two channels share off-pulse noise (|ρ| 0.18/0.14), which caps covariance-aware combining gain. Whether the coupling is INTERNAL (shared front-end) or EXTERNAL (common-mode RFI) is not established.",
    fix: "A terminated-input bench capture settles the origin; better isolation raises the ceiling." },
];

registerSelfTest("failureatlas", "every failure uses a known status", () =>
  FAILURES.every(f => CLSCSS[f.status]));
registerSelfTest("failureatlas", "at least 6 real negatives catalogued", () => FAILURES.length >= 6);
registerSelfTest("failureatlas", "every entry has mechanism + fix", () =>
  FAILURES.every(f => f.why && f.fix));

let sel = "absbearing";

function chip(status) {
  const map = { verified: "verified", preliminary: "preliminary", inconclusive: "inconclusive", negative: "negative result", not_tested: "not tested", retracted: "retracted", corrected: "corrected" };
  return el("span", { class: "badge " + (CLSCSS[status] || "partial"), text: map[status] || status });
}

export const failureAtlasLab = {
  id: "failureatlas", name: "Failure Atlas", icon: "⚠", tag: "what did NOT work",
  section: "LEARN", mode: "plots", params: {},

  panel(ctx) {
    const p = clear(ctx.els.params);
    p.append(h("Failure Atlas"));
    p.append(el("div", { class: "muted small", style: "margin:-2px 0 8px", text: "The negatives, first-class. Every entry is a real result that did NOT hold — with the number, the mechanism, and the fix." }));
    p.append(provChip("real", "measured negatives"));
    const list = el("div", { class: "failist", style: "margin-top:8px;display:flex;flex-direction:column;gap:4px" });
    FAILURES.forEach((f) => {
      const b = el("button", { class: "btn sm fail-item" + (f.id === sel ? " active" : ""), style: "text-align:left;white-space:normal;line-height:1.2", onclick: () => { sel = f.id; this.panel(ctx); this.update(ctx); } },
        [el("span", { text: f.title }), el("span", { class: "muted small", style: "display:block", text: f.num })]);
      list.append(b);
    });
    p.append(list);
    this.update(ctx);
  },

  update(ctx) {
    const f = FAILURES.find((x) => x.id === sel) || FAILURES[0];
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);

    // header card
    const head = el("div", { class: "card" });
    head.append(el("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" }, [el("strong", { text: f.title }), chip(f.status), el("span", { class: "muted small", text: "registry " + f.reg }), ...(f.hw ? [el("span", { class: "badge sim", text: "needs hardware" })] : [])]));
    head.append(metric("what killed it", f.num, { cls: "big" }));
    res.append(head);
    res.append(expl("Mechanism — why it fails", f.why));
    res.append(expl("What would actually fix it", f.fix));
    if (f.lab) res.append(el("button", { class: "btn sm", style: "margin-top:4px", onclick: () => ctx.handoff && ctx.handoff(f.lab), text: "→ open the " + f.lab + " lab" }));
    res.append(note("A negative result with an identified mechanism is a finding, not a gap. Catalogued so we don't re-walk it and so the next hardware iteration targets the real wall.", false));

    // optional small comparison plot
    if (f.bars) {
      const host = makePlot(grid, "fa-bar", true); host.classList.add("tall");
      const cols = f.bars.vals.map((_, i) => {
        if (f.bars.good === -1) return i === 0 ? COL.bad : COL.a;       // first bar is the problem
        if (f.bars.good === 0) return i === 0 ? COL.warn : COL.bad;     // lower is better; claimed vs reality
        return i === 0 ? COL.good : COL.bad;                            // higher is better
      });
      draw(host, [{ x: f.bars.labels, y: f.bars.vals, type: "bar", marker: { color: cols }, text: f.bars.vals.map(String), textposition: "auto" }],
        baseLayout(f.bars.unit, { yaxis: { title: f.bars.unit, gridcolor: "#1b2836" }, xaxis: { gridcolor: "#1b2836" } }));
    } else {
      grid.append(el("div", { class: "muted", style: "padding:24px;text-align:center", text: "This failure is qualitative — see the mechanism and fix. No single number does it justice." }));
    }
  },
};
