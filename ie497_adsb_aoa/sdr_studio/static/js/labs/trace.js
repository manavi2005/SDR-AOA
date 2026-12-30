// Measurement-to-Physics Trace (follow-up items 3 & 4).
// For each headline number: the full chain raw -> processing -> observable ->
// estimator -> uncertainty -> visualization, each step provenance-tagged, backed
// by the live CLAIM_REGISTRY so nothing on screen reads as more certain than it is.
import { el, clear, h, note, expl, metric } from "../ui.js";
import { provChip, registerSelfTest } from "../provenance.js";
import { loadRegistry, loadTraces, getClaim, STATUS_CSS, statusLabel } from "../phasorlab/registry.js";

const STAGES = ["raw", "processing", "observable", "estimator", "uncertainty", "viz"];
const STAGE_LABEL = { raw: "raw measurement", processing: "processing", observable: "observable", estimator: "estimator", uncertainty: "uncertainty", viz: "visualization" };

// pure structural self-test (no fetch): the stage vocabulary is the canonical chain.
registerSelfTest("trace", "canonical 6-stage chain defined", () =>
  STAGES.length === 6 && STAGES[0] === "raw" && STAGES[5] === "viz");

let REG = null, TR = null, sel = "coherence";

export const traceLab = {
  id: "trace", name: "Measurement → Physics", icon: "⌁", tag: "trace any number",
  section: "LEARN", mode: "plots", params: {},

  async panel(ctx) {
    if (!TR) { try { TR = await loadTraces(); } catch (e) { TR = { traces: [] }; } }
    if (!REG) { try { REG = await loadRegistry(); } catch (e) { REG = { claims: [] }; } }
    const p = clear(ctx.els.params);
    p.append(h("Measurement → Physics"));
    p.append(el("div", { class: "muted small", style: "margin:-2px 0 8px", text: "Pick any headline number to unfold its full derivation — raw IQ through to the picture — with the provenance of every step and its claim-registry status." }));
    const list = el("div", { style: "display:flex;flex-direction:column;gap:4px" });
    (TR.traces || []).forEach((t) => {
      list.append(el("button", { class: "btn sm" + (t.id === sel ? " active" : ""), style: "text-align:left;white-space:normal;line-height:1.2", onclick: () => { sel = t.id; this.panel(ctx); this.update(ctx); } },
        [el("span", { text: t.number })]));
    });
    p.append(list);
    p.append(note("The claim registry (23 entries) is the single source of truth. the proposal's fabricated figures (32,835 / 312 aircraft / ICC 0.955) are excluded by construction.", false));
    this.update(ctx);
  },

  update(ctx) {
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    const t = (TR && TR.traces || []).find((x) => x.id === sel);
    if (!t) { grid.append(el("div", { class: "muted", style: "padding:24px", text: "Select a number." })); return; }

    // ---- the chain, as a vertical provenance-tagged flow ----
    const flow = el("div", { class: "trace-flow", style: "display:flex;flex-direction:column;gap:0;padding:6px 2px" });
    flow.append(el("div", { style: "font-weight:600;font-size:15px;margin-bottom:8px", text: t.number }));
    STAGES.forEach((stg, i) => {
      const step = (t.chain || []).find((c) => c.stage === stg);
      if (!step) return;
      const card = el("div", { class: "card", style: "margin:0 0 2px;border-left:3px solid var(--line)" });
      card.append(el("div", { style: "display:flex;gap:8px;align-items:center;margin-bottom:3px" },
        [el("span", { class: "muted small", style: "min-width:96px;text-transform:uppercase;letter-spacing:.04em", text: STAGE_LABEL[stg] }), provChip(step.prov)]));
      card.append(el("div", { style: "font-size:13px;line-height:1.35", text: step.text }));
      flow.append(card);
      if (i < STAGES.length - 1) flow.append(el("div", { style: "text-align:center;color:var(--mut);font-size:14px;line-height:1", text: "↓" }));
    });
    grid.append(flow);

    // ---- the live registry card for this number ----
    const claim = REG ? getClaim(REG, t.reg) : null;
    res.append(h("Claim registry"));
    if (claim) {
      const card = el("div", { class: "card" });
      card.append(el("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:4px" },
        [el("strong", { text: claim.id }), el("span", { class: "badge " + (STATUS_CSS[claim.status] || "partial"), text: statusLabel(claim.status) })]));
      card.append(el("div", { class: "muted small", style: "margin-bottom:4px", text: "Proposed claim: " + claim.source_claim }));
      card.append(el("div", { style: "font-size:13px;line-height:1.4", text: claim.reality }));
      if (claim.mechanism_status) card.append(note("Mechanism: " + claim.mechanism_status + " — " + (claim.mechanism_note || ""), true));
      if (claim.attribution_status) card.append(note("Attribution: " + claim.attribution_status + " — " + (claim.attribution_note || ""), true));
      res.append(card);
    } else {
      res.append(note("No registry entry resolved for " + t.reg + ".", true));
    }
    if (t.trust) res.append(expl("Why you can trust it", t.trust));
    if (t.caveat) res.append(expl("What it does NOT mean", t.caveat));
    if (t.lab) res.append(el("button", { class: "btn sm", style: "margin-top:4px", onclick: () => ctx.handoff && ctx.handoff(t.lab), text: "→ see it live in the " + t.lab + " lab" }));
  },
};
