// Provenance + scientific-honesty layer shared by every lab.
//
// The whole Studio distinguishes five kinds of "truth" (spec section 13):
//   real        - measured directly from the recorded IQ / decoded messages
//   derived     - computed from measured quantities (an estimate, not a raw read)
//   synthetic   - produced by a controlled client-side simulation / positive-negative control
//   theory      - a closed-form / model prediction (CRLB, thermal model, array factor)
//   illustrative- a visual effect that communicates a process but is NOT a measurement
//
// Every interactive scientific model registers a self-test (spec section 14); the
// Studio can run them all and show pass/fail, so a claim that a model is validated
// is itself checkable in the UI.

import { el } from "./ui.js";

export const PROV = {
  real: { t: "REAL", cls: "prov-real", d: "measured from the recorded IQ / decoded messages" },
  derived: { t: "DERIVED", cls: "prov-derived", d: "computed from measured quantities" },
  synthetic: { t: "SYNTH", cls: "prov-synthetic", d: "controlled client-side simulation / control" },
  theory: { t: "THEORY", cls: "prov-theory", d: "closed-form / model prediction" },
  illustrative: { t: "ILLUSTRATIVE", cls: "prov-illustrative", d: "visual effect, not a measurement" },
};

// a small inline chip, e.g. provChip("real") or provChip("synthetic", "live sim")
export function provChip(kind, label) {
  const p = PROV[kind] || PROV.illustrative;
  return el("span", { class: "prov " + p.cls, title: p.d, text: label ? `${p.t} · ${label}` : p.t });
}

// a one-line legend of all five kinds (for a lab header or the global help)
export function provLegend(kinds) {
  const list = kinds || Object.keys(PROV);
  return el("div", { class: "prov-legend" }, list.map((k) => provChip(k)));
}

// standard lab header: title + description + optional provenance chips + optional
// "validated" affordance that runs this lab's self-tests on click.
export function labHeader(title, desc, { chips, testGroup } = {}) {
  const head = el("div", { class: "lab-head" }, [
    el("div", { class: "lab-title", text: title }),
    desc ? el("div", { class: "lab-desc", text: desc }) : null,
  ]);
  if (chips && chips.length) head.append(el("div", { class: "prov-legend", style: "margin-top:6px" }, chips.map((c) => provChip(c))));
  if (testGroup) head.append(selfTestChip(testGroup));
  return head;
}

// ---- self-test registry (spec section 14) -------------------------------- //
// A model registers `registerSelfTest(group, name, fn)`. fn() returns true (pass),
// false (fail), or { pass, detail }. runSelfTests(group) runs them synchronously.
const TESTS = {};
export function registerSelfTest(group, name, fn) {
  (TESTS[group] = TESTS[group] || []).push({ name, fn });
}
export function runSelfTests(group) {
  const list = TESTS[group] || [];
  return list.map(({ name, fn }) => {
    let r;
    try { r = fn(); } catch (e) { r = { pass: false, detail: "threw: " + e.message }; }
    if (typeof r === "boolean") r = { pass: r, detail: "" };
    return { name, pass: !!r.pass, detail: r.detail || "" };
  });
}
export function allTestGroups() { return Object.keys(TESTS); }

// a clickable "✓ validated (N tests)" chip that expands to the pass/fail list
export function selfTestChip(group) {
  const n = (TESTS[group] || []).length;
  const chip = el("button", { class: "selftest-chip", text: n ? `✓ ${n} validation test${n > 1 ? "s" : ""}` : "no tests" });
  const panel = el("div", { class: "selftest-panel hidden" });
  const wrap = el("div", { class: "selftest", style: "margin-top:8px" }, [chip, panel]);
  chip.addEventListener("click", () => {
    const open = panel.classList.toggle("hidden");
    if (open) return;            // was open, now hidden
    panel.innerHTML = "";
    const res = runSelfTests(group);
    const nPass = res.filter((r) => r.pass).length;
    chip.classList.toggle("ok", nPass === res.length);
    chip.classList.toggle("bad", nPass !== res.length);
    for (const r of res) {
      panel.append(el("div", { class: "selftest-row" }, [
        el("span", { class: "st-mark " + (r.pass ? "ok" : "bad"), text: r.pass ? "✓" : "✕" }),
        el("span", { class: "st-name", text: r.name }),
        r.detail ? el("span", { class: "st-detail", text: r.detail }) : null,
      ]));
    }
  });
  return wrap;
}

// assert helper for self-tests: within relative/absolute tolerance
export function approx(got, want, tol = 1e-6) {
  return Math.abs(got - want) <= tol * Math.max(1, Math.abs(want));
}
