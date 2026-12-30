// Guided Tours (spec section 12). Short, visually-driven walkthroughs that run
// through the ACTUAL interactive app: each step can deep-link into a live lab, and
// the user can take control at any moment. Static-safe (pure navigation + text).
import { el, clear, h, note } from "../ui.js";
import { labHeader, provChip } from "../provenance.js";

// each step: { t: title, b: body, lab?: id to open, params?: hand-off, do?: fn(ctx) }
const TOURS = [
  {
    id: "two-ant", icon: "⊹", title: "Why two antennas see many directions",
    sub: "1 baseline → a comb of possible bearings",
    steps: [
      { t: "One baseline, one measurement", b: "Two antennas measure a single inter-channel phase difference. At 1090 MHz with a ~3.3 m (≈12λ) spacing, many different arrival directions produce the SAME wrapped phase — a comb of aliases.", lab: "array" },
      { t: "See the comb", b: "In the Array Designer, switch to 'Array factor (3D)'. The repeated lobes are grating lobes: the directions the array cannot tell apart. A longer baseline sharpens the main lobe but adds MORE aliases.", lab: "array", params: {} },
      { t: "The consequence", b: "A single 2-element baseline gives precise RELATIVE bearing but ambiguous ABSOLUTE bearing. Breaking the ambiguity needs a second, differently-oriented baseline — not a cleverer algorithm. (Next tour shows why.)" },
    ],
  },
  {
    id: "fleet-probe", icon: "⚗", title: "Aircraft as probes of the receiver",
    sub: "turn the telescope around",
    steps: [
      { t: "Flip the problem", b: "Normally we use the receiver to locate aircraft. But hundreds of aircraft at known positions are a free, distributed calibration source — so we can use the FLEET to measure the receiver itself.", lab: "metrology", params: { view: "osc" } },
      { t: "A distributed frequency reference", b: "Averaging each aircraft's carrier offset cancels their independent transmitter offsets and leaves a common-mode term. On dec8 that is a smooth ~1.2 ppm receiver-LO drift (measured). Turn on a 'confound' and watch why common-mode is not, by itself, proof.", lab: "metrology", params: { view: "osc" } },
      { t: "The instrument, measured", b: "The same fleet reveals inter-channel noise coupling, a ~1% coherence floor, and the observability budget. The aircraft are the test equipment.", lab: "metrology", params: { view: "noise" } },
    ],
  },
  {
    id: "collapse", icon: "✴", title: "25,000 messages → ~13 looks",
    sub: "data volume is not information",
    steps: [
      { t: "A flood of messages", b: "dec8 has ~25,000 eligible messages from ~124 aircraft. It feels like a huge dataset.", lab: "infouniverse" },
      { t: "Watch it collapse", b: "Press 'Play the collapse'. Messages group into aircraft tracks (within-track correlation ICC≈0.9), then project onto the two information axes — leaving only ~13 effective looks on the weakly-constrained direction.", lab: "infouniverse" },
      { t: "The fix is geometry", b: "Switch the geometry to '4 sectors'. With the SAME message count the weak axis fills back in. So km-scale blind localization is an effective-sample-size / geometry limit — correctable with angular diversity, not a fundamental wall.", lab: "infouniverse", params: { config: "multi" } },
    ],
  },
  {
    id: "corr-noise", icon: "⚗", title: "Correlated noise eats combining gain",
    sub: "why coherent combining under-delivers",
    steps: [
      { t: "The ideal", b: "Summing two channels with independent noise should raise SNR by up to 3 dB. In the Noise instrument, the 'independent' preset gives exactly that.", lab: "metrology", params: { view: "noise" } },
      { t: "The reality", b: "The measured channels have |ρ|≈0.18 — only ~15–17 dB isolation. Load the 'dec8 (measured)' preset: the conventional combiner's gain drops below 3 dB because part of what you add is the same noise twice.", lab: "metrology", params: { view: "noise" } },
      { t: "The fix", b: "A covariance-aware combiner that whitens by the measured 2×2 noise covariance recovers most of the lost gain. The measurement motivates the method.", lab: "metrology", params: { view: "noise" } },
    ],
  },
  {
    id: "coh-vs-abs", icon: "⚗", title: "Coherent, yet hard to localize",
    sub: "within-burst ≠ across-session",
    steps: [
      { t: "High coherence", b: "Within a single burst the two channels track to a median coherence of 0.96 — the instrument is genuinely coherent.", lab: "metrology", params: { view: "coh" } },
      { t: "Unstable absolute phase", b: "Across bursts the inter-channel phase wanders by tens of degrees, and there is a ~1% coherence deficit that does NOT vanish as SNR rises — a systematic floor, not thermal noise.", lab: "metrology", params: { view: "coh" } },
      { t: "Why it matters", b: "Absolute localization needs stable absolute phase vs geometry, not just within-burst coherence. Combined with the 12λ ambiguity, that is what makes a blind absolute fix hard even with an excellent instrument." },
    ],
  },
  {
    id: "design-beats", icon: "🛰", title: "Design a better experiment",
    sub: "geometry beats a fancier estimator",
    steps: [
      { t: "The temptation", b: "When a fix is poor, the instinct is a more complicated estimator. The observability budget says the information simply isn't there along the weak axis — no estimator can create it.", lab: "infouniverse" },
      { t: "Spend the budget wisely", b: "In 'Design an Observatory', compare a longer single-baseline aperture against a non-coplanar array or a second traffic sector at equal cost. The design choice moves the score far more than algorithm choice.", lab: "observatory_game" },
      { t: "The lesson", b: "Angular diversity and coherence (experimental design) outrank algorithmic complexity. That is the through-line of the whole project." },
    ],
  },
];

let active = null, idx = 0, tourCtx = null;

function layer() { return document.getElementById("tour-layer"); }
function endTour() {
  const L = layer(); if (L) { L.classList.remove("on"); L.innerHTML = ""; }
  active = null;
}
function gotoLab(id, params) {
  if (!id) return;
  if (params && tourCtx) tourCtx.handoff = { lab: id, params };
  const nav = document.querySelector(`.navitem[data-lab="${id}"]`);
  if (nav) nav.click();   // activates the live lab; the tour card floats over it
}
function renderStep() {
  const L = layer(); if (!L || !active) return;
  const s = active.steps[idx];
  if (s.lab) gotoLab(s.lab, s.params);
  L.classList.add("on");
  L.innerHTML = "";
  const dots = el("div", { class: "tour-dots" }, active.steps.map((_, i) => el("i", { class: i === idx ? "on" : "" })));
  const card = el("div", { class: "tour-card" }, [
    el("div", { class: "tour-step", text: `${active.title}  ·  step ${idx + 1} / ${active.steps.length}` }),
    el("div", { class: "tour-title", text: s.t }),
    el("div", { class: "tour-body", text: s.b }),
    el("div", { class: "tour-nav" }, [
      el("button", { class: "btn sm", text: "◀ Back", onclick: () => { if (idx > 0) { idx--; renderStep(); } } }),
      el("button", { class: "btn sm primary", text: idx < active.steps.length - 1 ? "Next ▶" : "Finish", onclick: () => { if (idx < active.steps.length - 1) { idx++; renderStep(); } else endTour(); } }),
      s.lab ? el("button", { class: "btn sm", text: "⤓ Take control", title: "Dismiss the tour and explore this lab yourself", onclick: endTour }) : null,
      el("button", { class: "btn sm", text: "✕ Exit", onclick: endTour, style: "margin-left:4px" }),
      dots,
    ]),
  ]);
  L.append(card);
}

export const toursLab = {
  id: "tours", name: "Guided Tours", icon: "➤", tag: "5-minute walkthroughs",
  section: "LEARN", mode: "plots", params: {},

  deactivate() { endTour(); },

  panel(ctx) {
    tourCtx = ctx;
    const p = clear(ctx.els.params);
    p.append(labHeader("Guided Tours",
      "Six short, visual walkthroughs that run through the live application. Each step opens the real interactive lab behind the card — press 'Take control' at any moment to explore it yourself.",
      { chips: ["illustrative"] }));
    p.append(h("Tours"));
    for (const t of TOURS) {
      const row = el("div", { class: "list-item", style: "align-items:flex-start" }, [
        el("span", { class: "ic", text: t.icon, style: "font-size:15px;margin-top:1px" }),
        el("div", { style: "flex:1" }, [
          el("div", { class: "nm", style: "font-family:var(--sans);font-weight:600", text: t.title }),
          el("div", { class: "muted small", text: t.sub }),
        ]),
        el("span", { class: "pill", text: t.steps.length + " steps" }),
      ]);
      row.addEventListener("click", () => { active = t; idx = 0; renderStep(); });
      p.append(row);
    }
    p.append(note("Tours drive the real labs — nothing here is pre-recorded. A step that opens a lab shows that lab live behind the card.", false));
    clear(ctx.els.results);
  },

  update(ctx) {
    const grid = clear(ctx.els.plotHost);
    const wrap = el("div", { class: "card", style: "grid-column:1/-1;text-align:center;padding:40px 24px" }, [
      el("div", { style: "font-size:40px;margin-bottom:10px", text: "➤" }),
      el("div", { style: "font-size:17px;font-weight:700;margin-bottom:6px", text: "Pick a tour on the left" }),
      el("div", { class: "muted", style: "max-width:460px;margin:0 auto;line-height:1.6", text: "Each tour is ~3 steps and opens the live interactive labs as it goes. You stay in control — exit or take over at any step." }),
      el("div", { style: "margin-top:16px" }, [provChip("illustrative", "narration"), provChip("real", "labs behind it")]),
    ]);
    grid.append(wrap);
  },
};
