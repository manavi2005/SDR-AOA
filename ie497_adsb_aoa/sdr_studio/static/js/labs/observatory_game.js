// Design an Observatory (spec section 10) — a resource-budget design sandbox.
//
// You spend a credit budget on an interferometer: element count, array geometry,
// receiver architecture (coherent vs independent), recording duration, calibration
// gear, reference-oscillator quality, compute, and the measurement environment.
// The design is scored with TRANSPARENT, LABELLED equations (all provChip:'theory')
// on spatial observability, grating ambiguity, repeatability, sensitivity,
// calibration burden, final position uncertainty, and resource cost.
//
// Teaching point (made explicit below): experimental DESIGN — geometry / angular
// diversity / coherence — usually beats algorithmic complexity. A non-coplanar
// array or a second traffic sector helps far more than a fancier estimator.
//
// Cooperative sources only (ADS-B traffic that advertises its own position). No
// surveillance / adversarial framing.
//
// STATIC-SAFE: no ctx.API. Client-side math + the REAL dec8 budget from
// data/metrology.json (loaded via findings.loadMetrology()) shown as the anchor.
import { el, clear, slider, segmented, metric, kv, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, scene3dLayout, COL } from "../plot.js";
import { loadMetrology, SYS } from "../findings.js";
import { labHeader, provChip, registerSelfTest } from "../provenance.js";

let M = null;

// ---- design choices (costs are pedagogical credit values, provenance synthetic) ---
const GEOMS = [
  { value: "collinear", label: "Collinear" },
  { value: "L", label: "L-shape" },
  { value: "triangle", label: "Triangle" },
  { value: "square", label: "Square" },
  { value: "noncoplanar", label: "Non-coplanar" },
];
const GEOM_COST = { collinear: 0, L: 6, triangle: 9, square: 12, noncoplanar: 18 };
const CAL = { none: { red: 0.0, cost: 0, label: "None" }, basic: { red: 0.5, cost: 8, label: "Basic cal source" }, full: { red: 0.85, cost: 20, label: "Full (injection)" } };
const OSC = { tcxo: { rel: 0.55, cost: 0, label: "TCXO" }, ocxo: { rel: 0.80, cost: 12, label: "OCXO" }, gpsdo: { rel: 0.97, cost: 26, label: "GPSDO (disciplined)" } };
const ENV = {
  open: { stab: 0.95, mult: 0.15, label: "Open site" },
  urban: { stab: 0.60, mult: 0.85, label: "Urban multipath" },
  lakefront: { stab: 0.88, mult: 0.35, label: "Lakefront high-rise" },
};
const C_ANT = 8, C_ARCH = 24, C_COMPUTE = 3, C_DUR = 0.8;  // per-unit credit costs

// defaults ~ the real campaign setup (coherent 2–3ch collinear pair, lakefront, TCXO)
const P = { budget: 120, N: 3, geom: "collinear", arch: "coherent", durMin: 5, cal: "basic", osc: "tcxo", compute: 3, env: "lakefront" };

const clamp01 = (v) => Math.max(0, Math.min(1, v));

// ---------- geometry: real ENU coordinates (λ units) drive rank + conditioning ----
function positions(geom, N) {
  const A = (M?.meta?.system?.baseline_lambda) || SYS.baseline_lambda || 12; // design aperture (λ)
  const pos = [];
  if (geom === "collinear") {
    for (let i = 0; i < N; i++) pos.push([(N > 1 ? i / (N - 1) : 0) * A - A / 2, 0, 0]);
  } else if (geom === "L") {
    const half = Math.ceil(N / 2);
    for (let i = 0; i < N; i++) {
      if (i < half) pos.push([(half > 1 ? i / (half - 1) : 0) * A, 0, 0]);
      else { const j = i - half + 1, m = N - half; pos.push([0, (m > 0 ? j / m : 0) * A, 0]); }
    }
  } else {                                   // triangle / square / non-coplanar: ring
    for (let i = 0; i < N; i++) {
      const th = (2 * Math.PI * i) / N;
      const u = geom === "noncoplanar" ? (i % 2 ? A / 2 : -A / 2) * 0.5 : 0;   // lift alternate elements
      pos.push([(A / 2) * Math.cos(th), (A / 2) * Math.sin(th), u]);
    }
  }
  return pos;
}
// symmetric-2x2 eigen (largest first), as used by the observability budget
function eig2(a, b, d) {
  const tr = a + d, disc = Math.sqrt(Math.max(0, (tr * tr) / 4 - (a * d - b * b)));
  return { l1: tr / 2 + disc, l2: Math.max(tr / 2 - disc, 0) };
}
// measurement rank (axes with real baseline spread) + horizontal Fisher conditioning
function geomMetrics(geom, N) {
  const pos = positions(geom, N);
  const A = (M?.meta?.system?.baseline_lambda) || SYS.baseline_lambda || 12;
  const tol = 0.08 * A;
  let see = 0, snn = 0, sen = 0;
  const spread = [0, 0, 0];
  for (let i = 0; i < pos.length; i++) for (let j = i + 1; j < pos.length; j++) {
    const d = [pos[i][0] - pos[j][0], pos[i][1] - pos[j][1], pos[i][2] - pos[j][2]];
    for (let k = 0; k < 3; k++) spread[k] = Math.max(spread[k], Math.abs(d[k]));
    const h2 = Math.hypot(d[0], d[1]);
    if (h2 > 1e-9) { const uE = d[0] / h2, uN = d[1] / h2; see += uE * uE; snn += uN * uN; sen += uE * uN; }
  }
  const rank = spread.filter((s) => s > tol).length || 1;
  const { l1, l2 } = eig2(see, sen, snn);
  const kappa = Math.min(1e3, Math.sqrt(l1 / Math.max(l2, l1 * 1e-6 + 1e-9)));
  return { pos, rank, kappa };
}

// ---------- the scoring model (every term is THEORY, shown on screen) ------------
function evalDesign(p) {
  const g = geomMetrics(p.geom, p.N);
  const coh = p.arch === "coherent" ? 1 : 0.2;          // phase observability gate
  const osc = OSC[p.osc], env = ENV[p.env], cal = CAL[p.cal];

  // (1) spatial observability: dimensional diversity × aperture fill × coherence
  const obs = clamp01((g.rank / 3) * (1 - 1 / p.N) * coh);
  // (2) grating-lobe ambiguity (lower=better): rises with horizontal κ, falls with N
  const amb = clamp01(g.kappa / (g.kappa + (p.N - 1)));
  // (3) measurement repeatability: oscillator stability × site stability × coherence
  const rep = clamp01(osc.rel * env.stab * (p.arch === "coherent" ? 1 : 0.5));
  // (4) sensitivity: array gain (coherent 10·logN vs incoherent 5·logN) + integration + compute
  const gain_dB = (p.arch === "coherent" ? 10 : 5) * Math.log10(p.N)
    + 3 * Math.log10(1 + p.durMin / 5) + 2 * Math.log10(1 + p.compute / 3);
  const sens = clamp01(gain_dB / 18);
  // calibration burden (operational difficulty), reduced by calibration equipment
  const rawBurden = clamp01(0.25 * (p.N / 8) + 0.25 * (g.rank === 3 ? 1 : g.rank === 2 ? 0.5 : 0.1)
    + 0.30 * env.mult + 0.20 * (1 - osc.rel));
  const unmet = rawBurden * (1 - cal.red);

  // design quality Q (weights sum to 1) and final position uncertainty
  const Q = 0.34 * obs + 0.20 * (1 - amb) + 0.20 * rep + 0.26 * sens;
  const SIG_FLOOR = 0.05, SIG_CEIL = 5.0;                 // km
  const sigma_km = (SIG_FLOOR + (SIG_CEIL - SIG_FLOOR) * Math.pow(1 - Q, 1.5)) * (1 + unmet);

  // resource cost (credits) and feasibility vs budget
  const cost = Math.round(p.N * C_ANT + GEOM_COST[p.geom] + (p.arch === "coherent" ? C_ARCH : 0)
    + cal.cost + osc.cost + p.compute * C_COMPUTE + p.durMin * C_DUR);
  const feas = cost <= p.budget ? 1 : clamp01(p.budget / cost);
  const score = 100 * Q * feas;
  return { ...g, coh, obs, amb, rep, sens, gain_dB, rawBurden, unmet, Q, sigma_km, cost, feas, score };
}

// ---------- self-tests (spec section 14): limiting cases + monotonicity ----------
const TB = { budget: 1000, N: 4, geom: "square", arch: "coherent", durMin: 10, cal: "full", osc: "gpsdo", compute: 5, env: "open" };
registerSelfTest("observatory_game", "non-coplanar beats collinear on spatial observability (same elements)", () => {
  const a = evalDesign({ ...TB, geom: "collinear" }).obs, b = evalDesign({ ...TB, geom: "noncoplanar" }).obs;
  return { pass: b > a + 1e-9, detail: `obs collinear ${a.toFixed(3)} < non-coplanar ${b.toFixed(3)}` };
});
registerSelfTest("observatory_game", "coherent architecture scores strictly above independent (all else equal)", () => {
  const c = evalDesign({ ...TB, arch: "coherent" }).score, i = evalDesign({ ...TB, arch: "independent" }).score;
  return { pass: c > i + 1e-9, detail: `coherent ${c.toFixed(1)} > independent ${i.toFixed(1)}` };
});
registerSelfTest("observatory_game", "score is monotone in element count when within budget", () => {
  const s2 = evalDesign({ ...TB, N: 2 }).score, s5 = evalDesign({ ...TB, N: 5 }).score;
  return { pass: s5 > s2 + 1e-9, detail: `N=2 ${s2.toFixed(1)} < N=5 ${s5.toFixed(1)}` };
});
registerSelfTest("observatory_game", "lower position uncertainty for a maxed design than a minimal one", () => {
  const good = evalDesign({ ...TB, geom: "noncoplanar" }).sigma_km;
  const bad = evalDesign({ budget: 1000, N: 2, geom: "collinear", arch: "independent", durMin: 1, cal: "none", osc: "tcxo", compute: 1, env: "urban" }).sigma_km;
  return { pass: good < bad, detail: `σ ${good.toFixed(2)} km < ${bad.toFixed(2)} km` };
});

// ---------- the "what to build next" verdict -------------------------------------
function verdict(p, r) {
  if (r.cost > p.budget) return { cls: "m-bad", text: `Over budget by ${r.cost - p.budget} credits — trim compute, a pricier oscillator, or an element before this can be built.` };
  if (p.arch === "independent") return { cls: "m-bad", text: "Switch to a coherent receiver: inter-antenna phase observability is gated off, so spatial accuracy is capped no matter the estimator." };
  const parts = [["spatial observability", r.obs, "go non-coplanar / add a second traffic sector for angular diversity"],
    ["grating ambiguity", 1 - r.amb, "add elements or a 2-D (L / square) layout to break the 12 λ grating lobes"],
    ["repeatability", r.rep, "discipline the oscillator (OCXO → GPSDO) or move off heavy multipath"],
    ["sensitivity", r.sens, "add coherent elements or integrate longer / more compute"]];
  parts.sort((a, b) => a[1] - b[1]);
  const [name, , advice] = parts[0];
  return { cls: "m-warn", text: `Weakest term is ${name} (${parts[0][1].toFixed(2)}). Best next spend: ${advice}.` };
}

// ---------- the budget meter ------------------------------------------------------
function meter(cost, budget) {
  const frac = Math.min(1, cost / budget), over = cost > budget;
  const col = over ? COL.bad : frac > 0.85 ? COL.warn : COL.good;
  return el("div", { style: "margin:6px 0 2px" }, [
    el("div", { style: "display:flex;justify-content:space-between;font-size:11px;color:var(--fg2)" }, [
      el("span", { text: `${cost} / ${budget} credits` }),
      el("span", { class: "mono", style: `color:${col}`, text: over ? "OVER BUDGET" : `${budget - cost} free` })]),
    el("div", { style: "height:9px;border-radius:5px;background:var(--bg);border:1px solid var(--line2);overflow:hidden;margin-top:4px" }, [
      el("div", { style: `height:100%;width:${(frac * 100).toFixed(0)}%;background:${col};transition:width .15s` })]),
  ]);
}

export const observatoryGameLab = {
  id: "observatory_game", name: "Design an Observatory", icon: "🔭",
  tag: "experiment design > algorithms", section: "DESIGN", mode: "plots",
  flagship: false, params: {},

  applyParams(pp) { for (const k of ["budget", "N", "geom", "arch", "durMin", "cal", "osc", "compute", "env"]) if (pp[k] != null) P[k] = pp[k]; },
  deactivate() {},

  async panel(ctx) {
    if (!M) { try { M = await loadMetrology(); } catch (e) {} }
    const p = clear(ctx.els.params);
    p.append(labHeader("Design an Observatory",
      "Spend a credit budget on an interferometer for cooperative ADS-B traffic, then score the design. See why where and how you build (geometry, angular diversity, coherence) beats a fancier estimator.",
      { chips: ["theory", "synthetic", "real"], testGroup: "observatory_game" }));

    const seg = (k, opts) => p.append(segmented(opts, P[k], (v) => { P[k] = v; this.update(ctx); }));
    const sl = (k, label, o) => p.append(slider(label, { ...o, value: P[k] }, (v) => { P[k] = v; this.update(ctx); }));

    p.append(h("Resource budget"));
    sl("budget", "Budget", { min: 60, max: 260, step: 5, unit: "cr" });

    p.append(h("Aperture"));
    sl("N", "Antennas", { min: 2, max: 8, step: 1 });
    p.append(el("label", { class: "small muted", style: "display:block;margin:6px 0 3px", text: "Array geometry" }));
    seg("geom", GEOMS);
    p.append(el("label", { class: "small muted", style: "display:block;margin:8px 0 3px", text: "Receiver architecture" }));
    seg("arch", [{ value: "coherent", label: "Coherent" }, { value: "independent", label: "Independent" }]);

    p.append(h("Instrument"));
    p.append(el("label", { class: "small muted", style: "display:block;margin:2px 0 3px", text: "Reference oscillator" }));
    seg("osc", Object.keys(OSC).map((k) => ({ value: k, label: OSC[k].label.split(" ")[0] })));
    p.append(el("label", { class: "small muted", style: "display:block;margin:8px 0 3px", text: "Calibration equipment" }));
    seg("cal", Object.keys(CAL).map((k) => ({ value: k, label: k })));
    sl("durMin", "Recording", { min: 1, max: 60, step: 1, unit: "min" });
    sl("compute", "Compute budget", { min: 1, max: 10, step: 1, unit: "u" });

    p.append(h("Environment"));
    seg("env", Object.keys(ENV).map((k) => ({ value: k, label: ENV[k].label.split(" ")[0] })));

    p.append(el("button", { class: "btn sm", style: "margin-top:10px", text: "↺ real dec8 setup",
      onclick: () => { Object.assign(P, { budget: 120, N: 3, geom: "collinear", arch: "coherent", durMin: 5, cal: "basic", osc: "tcxo", compute: 3, env: "lakefront" }); this.panel(ctx); this.update(ctx); } }));
    p.append(note("Teaching point: experimental DESIGN usually beats algorithmic complexity. At equal element count a non-coplanar array (elevation observability) or a second traffic sector (angular diversity) buys more accuracy than any amount of extra compute on a collinear, single-sector baseline — the exact wall the real ADS-B campaign hit."));
  },

  update(ctx) {
    const grid = clear(ctx.els.plotHost);
    const res = clear(ctx.els.results);
    const r = evalDesign(P);

    // --- plot 1: array geometry in 3-D (collinear vs planar vs non-coplanar) ---
    const gp = makePlot(grid, "og-geom", true); gp.classList.add("tall");
    const col = P.arch === "coherent" ? COL.a : COL.mut;
    draw(gp, [{
      type: "scatter3d", mode: "markers+text",
      x: r.pos.map((q) => q[0]), y: r.pos.map((q) => q[1]), z: r.pos.map((q) => q[2]),
      text: r.pos.map((_, i) => "Rx" + (i + 1)), textposition: "top center", textfont: { color: "#9fb2c4", size: 9 },
      marker: { color: col, size: 6, symbol: "circle", line: { color: "#000", width: 1 } },
    }], scene3dLayout(`Array layout — rank ${r.rank}-D, ${P.arch} (${r.pos.length} elements, λ units)`,
      { xlabel: "East (λ)", ylabel: "North (λ)", zlabel: "Up (λ)", cube: true }));

    // --- plot 2: the labelled scorecard ---
    const sc = makePlot(grid, "og-score", false);
    draw(sc, [{
      type: "bar", orientation: "h",
      y: ["spatial obs", "ambiguity-free", "repeatability", "sensitivity"],
      x: [r.obs, 1 - r.amb, r.rep, r.sens],
      marker: { color: [COL.a, COL.b, COL.good, COL.src] },
    }], baseLayout("Design scorecard (0–1, higher better)", { xaxis: { range: [0, 1], gridcolor: "#1b2836" }, yaxis: { gridcolor: "#1b2836", automargin: true } }));

    // --- plot 3: design vs algorithm — the money shot ---
    const cp = makePlot(grid, "og-compare", false);
    const algo = evalDesign({ ...P, compute: 10 });                           // throw compute at it
    const design = evalDesign({ ...P, geom: "noncoplanar", arch: "coherent" }); // same elements, better geometry
    draw(cp, [{
      type: "bar", x: ["your design", "+ max compute<br>(estimator)", "+ non-coplanar<br>+ coherent"],
      y: [r.sigma_km, algo.sigma_km, design.sigma_km],
      marker: { color: [COL.warn, COL.mut, COL.good] }, text: [r.sigma_km, algo.sigma_km, design.sigma_km].map((v) => v.toFixed(2) + " km"), textposition: "outside", textfont: { color: "#9fb2c4", size: 10 },
    }], baseLayout("Position uncertainty σ — design vs more compute (lower better)", { yaxis: { title: "σ (km)", gridcolor: "#1b2836", rangemode: "tozero" }, xaxis: { gridcolor: "#1b2836" } }));

    // ===================== right-hand readout =====================
    res.append(h("Live score")); res.append(provChip("synthetic", "design model"));
    res.append(el("div", { class: "metric-grid", style: "margin-top:6px" }, [
      metric("Score", r.score.toFixed(0), { sub: r.feas < 1 ? `×${r.feas.toFixed(2)} feasibility` : "/ 100", cls: r.score > 65 ? "m-good" : r.score > 40 ? "m-warn" : "m-bad" }),
      metric("σ position", r.sigma_km < 1 ? (r.sigma_km * 1000).toFixed(0) + " m" : r.sigma_km.toFixed(2) + " km", { sub: "final uncertainty", cls: r.sigma_km < 0.5 ? "m-good" : r.sigma_km < 1.5 ? "m-warn" : "m-bad" }),
    ]));
    res.append(meter(r.cost, P.budget));
    const vd = verdict(P, r);
    res.append(el("div", { class: "note" + (vd.cls === "m-bad" ? " warn" : ""), style: "margin-top:8px" }, [el("b", { text: "Build next: " }), vd.text]));

    res.append(h("Design terms")); res.append(provChip("theory"));
    res.append(el("div", { class: "metric-grid", style: "margin-top:6px" }, [
      metric("Meas. rank", r.rank + "-D", { sub: ["—", "collinear", "planar", "non-coplanar"][r.rank] || "", cls: r.rank >= 3 ? "m-good" : r.rank === 2 ? "m-warn" : "m-bad" }),
      metric("Geometry κ", r.kappa >= 1e3 ? "∞" : r.kappa.toFixed(1), { sub: "1 = isotropic", cls: r.kappa > 5 ? "m-bad" : r.kappa > 2 ? "m-warn" : "m-good" }),
      metric("Array gain", r.gain_dB.toFixed(1) + " dB", { sub: P.arch === "coherent" ? "coherent" : "incoherent" }),
      metric("Cal burden", (r.unmet).toFixed(2), { sub: "unmet after gear", cls: r.unmet > 0.3 ? "m-warn" : "m-good" }),
    ]));

    res.append(h("Scoring equations")); res.append(provChip("theory"));
    const eqn = (t) => el("div", { class: "small mono", style: "color:var(--fg2);line-height:1.7;margin:1px 0", text: t });
    res.append(el("div", { class: "card", style: "margin-top:6px;padding:10px 12px" }, [
      eqn("obs = (rank/3)·(1−1/N)·coh"),
      eqn("amb = κ / (κ + (N−1))"),
      eqn("rep = osc·site·(coh?1:½)"),
      eqn("gain = k·log₁₀N + ∫t + compute"),
      eqn("Q = .34·obs +.20(1−amb) +.20·rep +.26·sens"),
      eqn("σ = σ₀ + (σ∞−σ₀)(1−Q)^1.5 · (1+burden)"),
      eqn("score = 100·Q·min(1, budget/cost)"),
      el("div", { class: "small muted", style: "margin-top:6px;line-height:1.5", text: "Assumptions: coh=1 coherent / 0.2 independent; κ from the horizontal baseline Fisher matrix; rank from ENU baseline spread; σ₀=0.05 km (great) → σ∞=5 km (poor). A model to reason with, not a calibrated predictor." }),
    ]));

    // cost breakdown
    res.append(h("Cost breakdown", `${r.cost} cr`));
    res.append(kv([
      [`${P.N} antennas`, P.N * C_ANT + " cr"],
      [`geometry (${P.geom})`, GEOM_COST[P.geom] + " cr"],
      ["architecture", (P.arch === "coherent" ? C_ARCH : 0) + " cr"],
      [`oscillator (${OSC[P.osc].label.split(" ")[0]})`, OSC[P.osc].cost + " cr"],
      [`calibration (${P.cal})`, CAL[P.cal].cost + " cr"],
      ["compute", P.compute * C_COMPUTE + " cr"],
      ["recording", Math.round(P.durMin * C_DUR) + " cr"],
    ]));

    // real anchor from the verified dec8 budget
    if (M?.observability) {
      const o = M.observability;
      res.append(h("Real campaign anchor — dec8"));
      res.append(el("div", { class: "row" }, [provChip("real", "dec8 measured"), provChip("synthetic", "multi-sector row")]));
      res.append(el("div", { class: "metric-grid", style: "margin-top:6px" }, [
        metric("Weak-axis looks", o.ess_weak.v.toFixed(1), { sub: `${(o.n_messages.v / 1000).toFixed(0)}k msgs · ICC ${o.icc.v.toFixed(2)}`, cls: "m-warn" }),
        metric("Geometry κ", o.kappa.v.toFixed(2), { sub: "single sector" }),
        metric("Blind error", `${o.err_empirical_km.v[0]}–${o.err_empirical_km.v[1]} km`, { sub: "empirical", cls: "m-bad" }),
        metric("Multi-sector", o.synth_multi_ess_weak.v.toFixed(0), { sub: "same msgs, 4 sectors", cls: "m-good" }),
      ]));
      res.append(note(`The real collinear single-sector receiver got only ~${o.ess_weak.v.toFixed(0)} effective looks on the weak axis from ${(o.n_messages.v / 1000).toFixed(0)}k cooperative messages (κ=${o.kappa.v.toFixed(2)}, blind error ${o.err_empirical_km.v[0]}–${o.err_empirical_km.v[1]} km). A synthetic 4-sector geometry with the SAME message count restores ~${o.synth_multi_ess_weak.v.toFixed(0)} looks. That is this game in one line: angular diversity, not a cleverer estimator, is the lever. (This is one measured campaign on one site, not a universal law.)`));
    }

    res.append(expl("Why design beats algorithms here",
      "Spatial observability is set by geometry (rank) and coherence; a collinear baseline is one null direction and an independent receiver cannot even read inter-antenna phase. No estimator recovers information the geometry never captured — it can only use what the array measured. Compute (bar 2) nudges sensitivity a little; a non-coplanar, coherent array (bar 3) changes the measurement itself and moves σ far more, at equal element count. The honest caveat: these are simple pedagogical equations, and the dec8 anchor is one measured site, so read the shapes and orderings, not the exact numbers."));
  },
};
