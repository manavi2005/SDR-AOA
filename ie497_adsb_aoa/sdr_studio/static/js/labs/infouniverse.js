// Information Universe (spec section 6) — flagship.
// Why thousands of messages are not thousands of independent observations.
// Static-safe: anchored to the REAL dec8 observability budget (metrology.json),
// with an interactive budget MODEL (clearly tagged) the user can manipulate.
import { el, clear, slider, segmented, metric, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, COL } from "../plot.js";
import { loadMetrology } from "../findings.js";
import { labHeader, provChip, registerSelfTest } from "../provenance.js";

let M = null;
// interactive budget parameters
const P = { N: 25000, nac: 124, sector: 30, icc: 0.9, noise: 100, el_spread: 8, config: "single" };
let stage = 0;          // collapse animation stage 0..3
let rafStop = null;

function randn() { let u = 0, v = 0; while (!u) u = Math.random(); while (!v) v = Math.random(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }

// build a synthetic sky of nac aircraft given the config, return azimuths (deg) + elevations
function skyAz(cfg, nac, sectorDeg, elSpread) {
  const az = [], el = [];
  for (let i = 0; i < nac; i++) {
    let a;
    if (cfg === "single") a = 250 + (Math.random() - 0.5) * sectorDeg;       // one narrow WSW sector
    else if (cfg === "multi") a = [60, 150, 250, 330][i % 4] + (Math.random() - 0.5) * sectorDeg;
    else a = Math.random() * 360;                                            // broadly distributed
    az.push(((a % 360) + 360) % 360);
    el.push(2 + Math.abs(randn()) * elSpread);
  }
  return { az, el };
}
// 2x2 Fisher information for receiver (E,N) from unit bearings, weighted by ess per aircraft
function fisherFromSky(az, wPerAc, sigmaDeg) {
  const D2R = Math.PI / 180;
  let fee = 0, fnn = 0, fen = 0;
  const scale = 1 / (sigmaDeg * D2R) ** 2;
  for (let i = 0; i < az.length; i++) {
    const b = [Math.sin(az[i] * D2R), Math.cos(az[i] * D2R)];   // bearing unit vector
    const w = wPerAc[i] * scale;
    fee += w * b[0] * b[0]; fnn += w * b[1] * b[1]; fen += w * b[0] * b[1];
  }
  return [[fee, fen], [fen, fnn]];
}
// eigendecomposition of symmetric 2x2 -> {l1>=l2, v1, v2}
function eig2(A) {
  const a = A[0][0], b = A[0][1], d = A[1][1];
  const tr = a + d, det = a * d - b * b;
  const disc = Math.sqrt(Math.max(0, tr * tr / 4 - det));
  const l1 = tr / 2 + disc, l2 = tr / 2 - disc;
  let v1; if (Math.abs(b) > 1e-12) v1 = norm([l1 - d, b]); else v1 = a >= d ? [1, 0] : [0, 1];
  return { l1, l2: Math.max(l2, 1e-9), v1, v2: [-v1[1], v1[0]] };
}
function norm(v) { const n = Math.hypot(v[0], v[1]) || 1; return [v[0] / n, v[1] / n]; }

// the interactive budget model (DERIVED/THEORY): N msgs, nac aircraft, ICC -> effective samples -> weak/strong looks
function budget(p) {
  const nbar = p.N / p.nac;
  const deff = 1 + (nbar - 1) * p.icc;                 // design effect from within-track correlation
  const essCluster = p.N / deff;
  const { az } = skyAz(p.config, p.nac, p.sector, p.el_spread);
  const w = az.map(() => essCluster / p.nac);          // spread effective samples across aircraft
  const F = fisherFromSky(az, w, p.noise);
  const e = eig2(F);
  const kappa = Math.sqrt(e.l1 / e.l2);                // condition number of the geometry
  // effective looks projected onto each axis ~ info share
  const essWeak = essCluster * e.l2 / (e.l1 + e.l2) * 2;   // 2x so an isotropic geometry gives ~essCluster
  const essStrong = essCluster * e.l1 / (e.l1 + e.l2) * 2;
  const sigmaE_km = 1 / Math.sqrt(e.l1) / 1000, sigmaN_km = 1 / Math.sqrt(e.l2) / 1000;
  return { nbar, deff, essCluster, essWeak, essStrong, kappa, e, F, az,
    sigmaWeak_km: 1 / Math.sqrt(e.l2) / 1000, sigmaStrong_km: 1 / Math.sqrt(e.l1) / 1000 };
}

registerSelfTest("infouniverse", "redundant samples (ICC→1) collapse to ~1 effective", () => {
  const b = budget({ ...P, icc: 0.999 });
  return { pass: b.essCluster < P.nac * 1.2, detail: `ESS=${b.essCluster.toFixed(0)} (≈nac)` };
});
registerSelfTest("infouniverse", "independent samples (ICC→0) keep all N", () => {
  const b = budget({ ...P, icc: 0 });
  return { pass: Math.abs(b.essCluster - P.N) < 1, detail: `ESS=${b.essCluster.toFixed(0)} (≈N)` };
});
registerSelfTest("infouniverse", "multi-sector geometry lowers κ vs single-sector", () => {
  const s = budget({ ...P, config: "single" }), m = budget({ ...P, config: "multi" });
  return { pass: m.kappa < s.kappa, detail: `single κ=${s.kappa.toFixed(1)}, multi κ=${m.kappa.toFixed(1)}` };
});

export const infoUniverseLab = {
  id: "infouniverse", name: "Information Universe", icon: "✴", tag: "effective information",
  flagship: true, mode: "plots", section: "INSTRUMENT", params: {},

  applyParams(pp) { if (pp.config) P.config = pp.config; },
  deactivate() { if (rafStop) { rafStop(); rafStop = null; } },

  async panel(ctx) {
    if (!M) { try { M = await loadMetrology(); } catch (e) {} }
    const p = clear(ctx.els.params);
    p.append(labHeader("Information Universe",
      "25,000 messages are not 25,000 independent observations. Watch them collapse into the handful of effective looks that actually constrain the receiver position — and see why angular diversity, not more data, is the fix.",
      { testGroup: "infouniverse" }));
    p.append(el("button", { class: "btn primary", style: "width:100%;margin:6px 0", text: "▶ Play the collapse", onclick: () => this.playCollapse(ctx) }));
    p.append(h("Source geometry"));
    p.append(segmented([{ value: "single", label: "1 sector" }, { value: "multi", label: "4 sectors" }, { value: "broad", label: "all-sky" }], P.config,
      (v) => { P.config = v; this.update(ctx); }));
    const sl = (k, label, o) => p.append(slider(label, { ...o, value: P[k] }, (v) => { P[k] = v; this.update(ctx); }));
    sl("N", "Messages", { min: 1000, max: 40000, step: 1000, fmt: (v) => (+v / 1000).toFixed(0) + "k" });
    sl("nac", "Aircraft", { min: 8, max: 200, step: 2 });
    sl("sector", "Sector width", { min: 5, max: 180, step: 5, unit: "°" });
    sl("icc", "Within-track corr (ICC)", { min: 0, max: 0.99, step: 0.01, fmt: (v) => (+v).toFixed(2) });
    sl("noise", "Phase residual σ", { min: 20, max: 150, step: 5, unit: "°" });
    p.append(el("button", { class: "btn sm", style: "margin-top:6px", text: "↺ dec8 (measured anchor)", onclick: () => { Object.assign(P, { N: 25000, nac: 124, sector: 30, icc: 0.9, noise: 100, config: "single" }); this.panel(ctx); this.update(ctx); } }));
    p.append(note("The interactive budget is a MODEL (effective-sample-size + 2×2 Fisher geometry); the dec8 numbers shown as reference are REAL and independently verified. A narrow sector + high within-track correlation is exactly the dec8 situation: ~25k messages → ~137 cluster samples → ~13 looks on the weak axis. Switch to 4 sectors and watch the weak axis fill in — the limit is geometry, not data volume.", false));
  },

  update(ctx) {
    if (!M) return;
    if (rafStop) { rafStop(); rafStop = null; }
    this.render(ctx, 3);  // fully collapsed static view
  },

  playCollapse(ctx) {
    if (rafStop) { rafStop(); rafStop = null; }
    let t0 = null, s = 0;
    const steps = [0, 1, 2, 3], dwell = 1100;
    const step = (ts) => {
      if (t0 === null) t0 = ts;
      const idx = Math.min(3, Math.floor((ts - t0) / dwell));
      if (idx !== s) { s = idx; this.render(ctx, s); }
      if (s < 3) raf = requestAnimationFrame(step); else rafStop = null;
    };
    let raf = requestAnimationFrame(step);
    rafStop = () => cancelAnimationFrame(raf);
    this.render(ctx, 0);
  },

  render(ctx, st) {
    const b = budget(P);
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    const D2R = Math.PI / 180;
    // ----- main collapse panel -----
    const main = makePlot(grid, "iu-main", true); main.classList.add("tall");
    // sample points: subsample N into a sky scatter, colored by aircraft
    const nPts = Math.min(1800, P.N);
    const { az, el } = skyAz(P.config, P.nac, P.sector, P.el_spread);
    const traces = [];
    if (st <= 1) {
      // stage 0: all messages as points; stage 1: grouped to aircraft centroids
      const xs = [], ys = [], cs = [];
      for (let i = 0; i < nPts; i++) {
        const ac = i % P.nac;
        const spreadA = st === 0 ? (Math.random() - 0.5) * 6 : 0;
        const spreadE = st === 0 ? (Math.random() - 0.5) * 2 : 0;
        xs.push((az[ac] + spreadA)); ys.push(el[ac] + spreadE); cs.push(ac);
      }
      traces.push({ x: xs, y: ys, mode: "markers", type: "scattergl",
        marker: { color: cs, colorscale: "Portland", size: st === 0 ? 3 : 6, opacity: st === 0 ? 0.35 : 0.85 } });
    } else {
      // stage 2/3: aircraft centroids + the weak/strong info axes
      traces.push({ x: az, y: el, mode: "markers", type: "scattergl",
        marker: { color: COL.a, size: 7, opacity: 0.8 }, name: "aircraft" });
    }
    const title = ["① every eligible message", "② grouped into aircraft tracks", "③ projected onto the two information axes", "④ what actually constrains the fix"][st];
    draw(main, traces, baseLayout(title, { xaxis: { title: "azimuth (°)", gridcolor: "#1b2836", range: [0, 360] }, yaxis: { title: "elevation (°)", gridcolor: "#1b2836", range: [0, 40] } }));

    // ----- uncertainty ellipse (always) -----
    const ell = makePlot(grid, "iu-ell", false);
    const { l1, l2, v1, v2 } = b.e;
    const sMax = 1 / Math.sqrt(l2) / 1000, sMin = 1 / Math.sqrt(l1) / 1000; // km (weak = larger)
    const ex = [], ey = [];
    for (let a = 0; a <= 360; a += 6) {
      const c = Math.cos(a * D2R), s = Math.sin(a * D2R);
      ex.push(v2[0] * sMax * c + v1[0] * sMin * s);
      ey.push(v2[1] * sMax * c + v1[1] * sMin * s);
    }
    draw(ell, [
      { x: ex, y: ey, mode: "lines", line: { color: COL.warn, width: 2 }, fill: "toself", fillcolor: "rgba(242,180,91,0.08)", name: "1σ error" },
      { x: [0, v2[0] * sMax], y: [0, v2[1] * sMax], mode: "lines+markers", line: { color: COL.bad, width: 2 }, name: "weak axis", marker: { size: 4 } },
    ], baseLayout("Receiver-position uncertainty (km)", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 } }, xaxis: { title: "E (km)", gridcolor: "#1b2836", scaleanchor: "y" }, yaxis: { title: "N (km)", gridcolor: "#1b2836" } }));

    // ----- redundant vs complementary bars -----
    const cmp = makePlot(grid, "iu-cmp", false);
    const confs = ["single", "multi", "broad"];
    const essW = confs.map((c) => budget({ ...P, config: c }).essWeak);
    draw(cmp, [{ x: ["1 sector", "4 sectors", "all-sky"], y: essW, type: "bar", marker: { color: [COL.bad, COL.a, COL.good] } }],
      baseLayout("Weak-axis effective looks by geometry", { xaxis: { gridcolor: "#1b2836" }, yaxis: { title: "effective looks", gridcolor: "#1b2836" } }));

    // ----- metrics: the collapse numbers -----
    res.append(h("The collapse (model)", "")); res.append(provChip("derived"));
    res.append(el("div", { class: "metric-grid", style: "margin-top:6px" }, [
      metric("Messages", (P.N / 1000).toFixed(0) + "k", { sub: "raw" }),
      metric("Cluster ESS", b.essCluster.toFixed(0), { sub: `deff ${b.deff.toFixed(0)}×`, cls: "m-warn" }),
      metric("Weak-axis looks", b.essWeak.toFixed(1), { sub: "what constrains N", cls: b.essWeak < 20 ? "m-bad" : "m-good" }),
      metric("Geometry κ", b.kappa.toFixed(1), { sub: "1 = isotropic", cls: b.kappa > 3 ? "m-bad" : b.kappa > 1.5 ? "m-warn" : "m-good" }),
    ]));
    res.append(el("div", { class: "metric-grid" }, [
      metric("σ weak axis", b.sigmaWeak_km < 10 ? b.sigmaWeak_km.toFixed(2) + " km" : "∞", { cls: "m-bad", sub: "poorly constrained" }),
      metric("σ strong axis", b.sigmaStrong_km.toFixed(2) + " km", { cls: "m-good", sub: "well constrained" }),
    ]));
    res.append(h("dec8 — measured", "")); res.append(provChip("real"));
    const o = M.observability;
    res.append(el("div", { class: "metric-grid", style: "margin-top:6px" }, [
      metric("Messages", (o.n_messages.v / 1000).toFixed(1) + "k", { sub: `${o.n_aircraft.v} aircraft` }),
      metric("Cluster ESS", o.ess_cluster.v.toFixed(0), { sub: `ICC ${o.icc.v.toFixed(2)}` }),
      metric("Weak looks", o.ess_weak.v.toFixed(1), { sub: "verified", cls: "m-accent" }),
      metric("Multi-sector", o.synth_multi_ess_weak.v.toFixed(0), { sub: "same N, 4 sectors", cls: "m-good" }),
    ]));
    res.append(note(`Real dec8: ${(o.n_messages.v / 1000).toFixed(1)}k messages collapse to ${o.ess_cluster.v.toFixed(0)} cluster samples and only ${o.ess_weak.v.toFixed(1)} effective looks on the weak spatial axis (κ=${o.kappa.v.toFixed(2)}). A synthetic multi-sector geometry with the SAME message count restores ~${o.synth_multi_ess_weak.v.toFixed(0)} looks — so km-scale blind localization is an effective-sample-size / geometry limit, correctable with angular diversity, NOT a fundamental wall.`, false));
    res.append(expl("Redundant vs complementary observations",
      "Two messages from the same aircraft seconds apart point in almost the same direction — they are redundant and barely add information (the within-track correlation, ICC≈0.9, is why 25k messages act like ~137). Two messages from aircraft in different sectors point in different directions — they are complementary and each adds a genuinely new constraint. The weak-axis 'looks' count the complementary information along the direction the geometry constrains least; more redundant data cannot lift it, but angular diversity can."));
  },
};
