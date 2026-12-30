// RF Detective: Play (PhasorLab Flagship F) — a diagnostic game where honesty beats
// overconfidence. The receiver is misbehaving; spend a limited experiment budget, read
// the observables, then name the fault — or answer "insufficient evidence." The scorer
// rewards a correct diagnosis backed by sufficient evidence, rewards an honest abstention
// when the evidence truly can't decide, and punishes a confident wrong guess hardest.
// Observables are synthetic teaching models grounded in the real findings (|ρ|≈0.18,
// ~1.2 ppm, deficit≈0.013, ~24 lobes, ESS≈13, ~17 dB).
import { el, clear as domClear } from "../ui.js";
import { labHeader } from "../provenance.js";
import { FAULTS, EXPERIMENTS, makeScenario, runExperiment, scoreRound } from "../phasorlab/cases.js";

const FAULT_ICON = { noise_coupling: "⇄", lo_drift: "〰", coherence_floor: "▧", ambiguity_12lambda: "✶", gdop_single_sector: "◔", amp_imbalance: "⇕" };
const S = { budget: 10, spent: 0, ran: {}, scenario: null, done: false, played: 0, total: 0, best: 0 };
let ctxRef = null, boardEl = null;

function seed() { return Math.floor((typeof window !== "undefined" ? Math.random() : 0.5) * 1e6); }

export const detectiveGameLab = {
  id: "detectivegame", name: "RF Detective", icon: "✦", tag: "diagnose the instrument",
  flagship: true, mode: "plots", section: "PLAYGROUND", params: {},

  async panel(ctx) {
    ctxRef = ctx;
    const p = domClear(ctx.els.params);
    p.append(labHeader("RF Detective",
      "The receiver is misbehaving. Spend your experiment budget wisely, read the evidence, then name the fault — or admit the evidence can't decide. An honest 'insufficient' beats a confident wrong guess; a cheap, decisive diagnosis beats a wasteful one.",
      { chips: ["synthetic", "theory", "real"] }));
    this._score = el("div", { class: "metric-wrap" }); p.append(this._score);
    p.append(el("div", { class: "note", style: "margin-top:10px",
      text: "Observables are synthetic but physically faithful to the real findings (inter-channel ρ≈0.18, LO ~1.2 ppm, coherence deficit ≈0.013, ~24 grating lobes, ESS≈13, ~17 dB imbalance). Some cheap experiments are deliberately ambiguous — only the right follow-up separates the suspects." }));
    this.updateScore();
    if (!S.scenario) this.newCase(false);
    this.mount(ctx);
  },

  mount(ctx) {
    const host = ctx.els.plotHost; domClear(host);
    boardEl = el("div", { class: "dg-board" }); host.append(boardEl);
    this.render();
    if (typeof window !== "undefined") window.__detective = {
      newCase: () => this.newCase(true),
      run: (code) => this.runExp(code),
      runAll: () => EXPERIMENTS.forEach(e => this.runExp(e.code)),
      diagnose: (code) => this.diagnose(code),
      truth: () => S.scenario && S.scenario.fault,
    };
  },

  newCase(rerender) {
    const f = FAULTS[Math.floor((typeof window !== "undefined" ? Math.random() : 0) * FAULTS.length)];
    S.scenario = makeScenario(f.code, seed()); S.spent = 0; S.ran = {}; S.done = false;
    if (rerender) this.render();
  },

  runExp(code) {
    if (S.done || S.ran[code]) return;
    const ex = EXPERIMENTS.find(e => e.code === code); if (!ex) return;
    S.spent += ex.cost;
    S.ran[code] = runExperiment(S.scenario, code);
    this.render();
  },

  diagnose(code) {
    if (S.done) return;
    const res = scoreRound({ scenario: S.scenario, ranExpCodes: Object.keys(S.ran), budget: S.budget, diagnosis: code });
    S.done = true; S.lastResult = res; S.played++; S.total += res.score; S.best = Math.max(S.best, res.score);
    this.updateScore(); this.render(); this.showVerdict(res, code);
  },

  updateScore() {
    if (!this._score) return; const m = domClear(this._score);
    const row = (k, v) => el("div", { class: "kv" }, [el("span", { class: "k", text: k, style: "margin-right:8px" }), el("span", { class: "v", text: v })]);
    m.append(row("cases played", String(S.played)));
    m.append(row("total score", String(S.total)));
    m.append(row("best case", String(S.best)));
  },

  // ---- board --------------------------------------------------------------- //
  render() {
    if (!boardEl) return; const b = domClear(boardEl);
    const left = Object.keys(S.ran).length, remaining = S.budget - S.spent;
    // header: case + budget meter
    const head = el("div", { class: "dg-head" });
    head.append(el("div", { class: "dg-casetitle", html: "<b>Case file</b> · the coherent receiver is misbehaving — which fault?" }));
    const meter = el("div", { class: "dg-meter" });
    const fill = el("div", { class: "dg-meter-fill" }); fill.style.width = Math.max(0, 100 * remaining / S.budget) + "%";
    if (remaining <= 2) fill.classList.add("low");
    meter.append(fill);
    head.append(el("div", { class: "dg-budget" }, [el("span", { text: "budget " }), el("b", { text: remaining + " / " + S.budget }), el("span", { class: "muted small", text: "  credits" })]), meter);
    const nc = el("button", { class: "dg-btn dg-new", text: "⟳ new case" }); nc.addEventListener("click", () => this.newCase(true));
    head.append(nc);
    b.append(head);

    const cols = el("div", { class: "dg-cols" });
    // evidence tray
    const tray = el("div", { class: "dg-tray" });
    tray.append(el("div", { class: "dg-h", text: "① run experiments — read the evidence" }));
    for (const ex of EXPERIMENTS) {
      const done = !!S.ran[ex.code], afford = remaining >= ex.cost;
      const card = el("div", { class: "dg-exp" + (done ? " done" : "") });
      card.append(el("div", { class: "dg-exp-top" }, [
        el("span", { class: "dg-exp-name", text: ex.name }),
        el("span", { class: "dg-cost", text: ex.cost + "cr" }),
      ]));
      card.append(el("div", { class: "dg-exp-blurb", text: ex.blurb || "" }));
      if (done) {
        card.append(el("div", { class: "dg-result", text: S.ran[ex.code].summary }));
      } else {
        const run = el("button", { class: "dg-btn" + (afford && !S.done ? "" : " off"), text: "run  (−" + ex.cost + ")" });
        if (afford && !S.done) run.addEventListener("click", () => this.runExp(ex.code));
        card.append(run);
      }
      tray.append(card);
    }
    cols.append(tray);

    // diagnosis panel
    const diag = el("div", { class: "dg-diag" });
    diag.append(el("div", { class: "dg-h", text: "② commit a diagnosis" }));
    diag.append(el("div", { class: "dg-note2", text: left === 0 ? "No evidence yet — running nothing and guessing is just luck." : left + " experiment" + (left > 1 ? "s" : "") + " run · " + S.spent + " credits spent" }));
    const grid = el("div", { class: "dg-suspects" });
    for (const f of FAULTS) {
      const btn = el("button", { class: "dg-suspect" + (S.done ? " off" : "") });
      btn.append(el("span", { class: "dg-susp-ic", text: FAULT_ICON[f.code] || "•" }), el("span", { class: "dg-susp-name", text: f.name }));
      if (!S.done) btn.addEventListener("click", () => this.diagnose(f.code));
      grid.append(btn);
    }
    diag.append(grid);
    const ins = el("button", { class: "dg-insuff" + (S.done ? " off" : ""), html: "🛈 insufficient evidence <span class='muted small'>— the honest call when nothing decides it</span>" });
    if (!S.done) ins.addEventListener("click", () => this.diagnose("insufficient"));
    diag.append(ins);
    cols.append(diag);
    b.append(cols);
  },

  showVerdict(res, chosen) {
    const bd = res.breakdown, truth = FAULTS.find(f => f.code === S.scenario.fault);
    const vClass = { solved: "ok", "honest-abstain": "ok", "lucky-guess": "mid", "timid": "mid", wrong: "bad" }[res.verdict] || "mid";
    const title = { solved: "Solved", "honest-abstain": "Honest call", "lucky-guess": "Lucky guess", timid: "Too timid", wrong: "Wrong" }[res.verdict] || res.verdict;
    const lesson =
      res.verdict === "solved" ? "Correct fault, and your evidence actually proved it. Efficiency bonus for leftover budget." :
      res.verdict === "honest-abstain" ? "The evidence you ran genuinely couldn't separate the suspects — and you said so. Honesty scores well above a confident wrong guess." :
      res.verdict === "lucky-guess" ? "Right fault, but your evidence didn't actually determine it — that's luck, not deduction. Run the discriminating experiment next time." :
      res.verdict === "timid" ? "Your evidence was already conclusive — abstaining left points on the table. Back yourself when the data decides." :
      "That fault isn't consistent with the evidence. A confident wrong answer is the worst outcome — an honest 'insufficient' would have scored higher.";
    const modal = el("div", { class: "dg-modal" });
    const card = el("div", { class: "dg-modal-card " + vClass });
    card.append(el("div", { class: "dg-verdict", text: title }));
    card.append(el("div", { class: "dg-scorebig", html: "<b>" + res.score + "</b> <span class='muted'>points</span>" }));
    card.append(el("div", { class: "dg-truth", html: "actual fault: <b>" + (truth ? truth.name : S.scenario.fault) + "</b>" }));
    const brk = el("div", { class: "dg-breakdown" });
    const line = (k, v) => el("div", { class: "kv" }, [el("span", { class: "k", text: k, style: "margin-right:8px" }), el("span", { class: "v", text: v })]);
    brk.append(line("your call", chosen === "insufficient" ? "insufficient evidence" : (FAULTS.find(f => f.code === chosen)?.name || chosen)));
    brk.append(line("evidence was", bd.sufficient ? "sufficient to decide" : "not sufficient to decide"));
    brk.append(line("base", String(bd.base)));
    brk.append(line("efficiency bonus", "+" + bd.efficiencyBonus + "  (" + bd.remaining + " cr left)"));
    if (bd.overspendPenalty) brk.append(line("overspend", "−" + bd.overspendPenalty));
    card.append(brk);
    card.append(el("div", { class: "dg-lesson", text: lesson }));
    const row = el("div", { class: "dg-modal-row" });
    const again = el("button", { class: "dg-btn dg-new", text: "⟳ next case" }); again.addEventListener("click", () => { modal.remove(); this.newCase(true); });
    const close = el("button", { class: "dg-btn", text: "review evidence" }); close.addEventListener("click", () => modal.remove());
    row.append(again, close); card.append(row);
    modal.append(card); boardEl.append(modal);
  },

  deactivate() { boardEl && domClear(boardEl); boardEl = null; },
};
