import { el, clear, slider, segmented, metric, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, surface3d, COL } from "../plot.js";

let landView = "2d";

const P = { n_aircraft: 60, az_lo: 200, az_hi: 320, el_lo: 1, el_hi: 15,
  range_km_lo: 8, range_km_hi: 45, true_E: 30, true_N: -20,
  phase_noise_deg: 8, struct_amp_deg: 0, struct_az_deg: 0, prior_half_m: 400, grid_n: 41 };

export const localizationLab = {
  id: "localization", name: "Self-Localization", icon: "⊕", tag: "receiver fix",
  mode: "plots", params: P,

  applyParams(p) {
    if (p.landView) landView = p.landView;
    for (const k of ["struct_amp_deg", "struct_az_deg", "phase_noise_deg", "n_aircraft"]) if (p[k] != null) P[k] = p[k];
  },

  panel(ctx) {
    const p = clear(ctx.els.params);
    p.append(el("div", { class: "lab-title", text: "Receiver Self-Localization" }));
    p.append(el("div", { class: "lab-desc", text: "Estimate the receiver position from many aircraft at known locations via wrapped inter-antenna phase. Inject a structured error and watch a formally-precise fix go systematically wrong." }));
    p.append(h("Landscape view"));
    p.append(segmented([{ value: "2d", label: "2D heatmap" }, { value: "3d", label: "3D terrain" }], landView,
      (v) => { landView = v; this.update(ctx); }));
    const sl = (k, label, o) => p.append(slider(label, { ...o, value: P[k] }, (v) => { P[k] = v; this.update(ctx); }));
    p.append(h("Traffic geometry"));
    sl("n_aircraft", "Aircraft", { min: 8, max: 160, step: 2 });
    sl("az_lo", "Az from", { min: 0, max: 360, step: 5, unit: "°" });
    sl("az_hi", "Az to", { min: 0, max: 360, step: 5, unit: "°" });
    sl("el_hi", "Max elevation", { min: 3, max: 40, step: 1, unit: "°" });
    sl("range_km_hi", "Max range", { min: 10, max: 80, step: 1, unit: "km" });
    p.append(h("Truth & noise"));
    sl("true_E", "True E", { min: -200, max: 200, step: 5, unit: "m" });
    sl("true_N", "True N", { min: -200, max: 200, step: 5, unit: "m" });
    sl("phase_noise_deg", "Phase noise", { min: 0, max: 30, step: 1, unit: "°" });
    p.append(h("Structured error (multipath-like)"));
    sl("struct_amp_deg", "ℓ=1 amplitude", { min: 0, max: 120, step: 2, unit: "°" });
    sl("struct_az_deg", "ℓ=1 bearing", { min: 0, max: 360, step: 10, unit: "°" });
    p.append(h("Estimator"));
    sl("prior_half_m", "Prior box ±", { min: 100, max: 800, step: 20, unit: "m" });
    p.append(el("button", { class: "btn", text: "⟳ Monte-Carlo (100)", onclick: () => monteCarlo(ctx) }));
    p.append(note("Blind: the estimator grid-searches the prior box; it never uses the true position. A directional (ℓ=1) phase error biases the fix while the thermal CRLB stays small — the 'precise but wrong' trap."));
  },

  async update(ctx) {
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    ctx.setStatus("localizing…", true);
    let d;
    try { d = await ctx.API.localize(ctx.Store.get(), { ...P, landscape: true, grid_n: P.grid_n }); }
    catch (e) { res.append(note("error: " + e.message, true)); ctx.setStatus("ready"); return; }
    ctx.setStatus("ready");
    // objective landscape — 2D heatmap or 3D terrain
    const L = d.landscape;
    const land = makePlot(grid, "loc-land", true);
    if (landView === "3d") {
      land.classList.add("tall");
      surface3d(land, { x: L.E, y: L.N, z: L.cost, colorscale: "Viridis", reverse: true,
        title: "Objective terrain (wrapped-phase cost — valleys are candidate fixes)",
        xlabel: "receiver E (m)", ylabel: "receiver N (m)", zlabel: "cost",
        markers: [
          { x: d.true[0], y: d.true[1], z: sampleCost(L, d.true[0], d.true[1]), color: COL.good, symbol: "diamond", name: "true" },
          { x: d.est[0], y: d.est[1], z: sampleCost(L, d.est[0], d.est[1]), color: COL.bad, symbol: "cross", name: "estimate" },
        ] });
    } else {
      draw(land, [
        { type: "heatmap", x: L.E, y: L.N, z: L.cost, colorscale: "Viridis", reversescale: true, showscale: false },
        { type: "scatter", mode: "markers", x: [d.true[0]], y: [d.true[1]], marker: { color: COL.good, size: 13, symbol: "star", line: { color: "#000", width: 1 } }, name: "true" },
        { type: "scatter", mode: "markers", x: [d.est[0]], y: [d.est[1]], marker: { color: COL.bad, size: 12, symbol: "x" }, name: "estimate" },
      ], baseLayout("Objective landscape (wrapped-phase cost)", {
        xaxis: { title: "receiver E (m)", gridcolor: "#1b2836", scaleanchor: "y" }, yaxis: { title: "receiver N (m)", gridcolor: "#1b2836" } }));
    }
    // traffic sky (polar az/el)
    const sky = makePlot(grid, "loc-sky", false);
    draw(sky, [{ type: "scatterpolar", mode: "markers", theta: d.traffic_az, r: d.traffic_el,
      marker: { color: d.traffic_el, colorscale: "YlOrRd", size: 6, showscale: false } }],
      { ...baseLayout("Traffic (az × elevation)"), polar: { bgcolor: "rgba(0,0,0,0)",
        radialaxis: { range: [0, Math.max(20, P.el_hi)], gridcolor: "#1b2836", tickfont: { color: "#6b7f93", size: 9 } },
        angularaxis: { rotation: 90, direction: "clockwise", gridcolor: "#1b2836", tickfont: { color: "#9fb2c4", size: 9 } } } });
    // gauge cost vs baseline scale
    const gauge = makePlot(grid, "loc-gauge", false);
    draw(gauge, [{ x: d.gauge.scale, y: d.gauge.cost, line: { color: COL.warn, width: 2 } }],
      baseLayout("Baseline-length gauge (cost vs scale)", { xaxis: { title: "baseline scale", gridcolor: "#1b2836" }, yaxis: { title: "cost", gridcolor: "#1b2836" } }));

    // metrics
    res.append(h("Fix"));
    const f = d.fisher;
    res.append(el("div", { class: "metric-grid" }, [
      metric("Error", d.error_m.toFixed(1) + " m", { cls: d.error_m < 30 ? "m-good" : d.error_m < 100 ? "m-warn" : "m-bad", sub: "estimate − truth" }),
      metric("CRLB σ", `${f.crlb_sigma_E_m.toFixed(1)} / ${f.crlb_sigma_N_m.toFixed(1)} m`, { sub: "E / N (thermal)" }),
    ]));
    if (P.struct_amp_deg > 0 && d.error_m > 2 * Math.max(f.crlb_sigma_N_m, f.crlb_sigma_E_m)) {
      res.append(note(`Bias ${d.error_m.toFixed(0)} m ≫ CRLB ${f.crlb_sigma_N_m.toFixed(1)} m: a precise-looking estimate that is systematically wrong. The structured phase error is unobservable to the thermal variance.`, true));
    }
    res.append(h("Geometry (Fisher)"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Info rank", `${f.info_rank}/2`, { cls: f.info_rank >= 2 ? "m-good" : "m-bad" }),
      metric("Aircraft", String(d.n_aircraft), { sub: "known-position" }),
    ]));
    res.append(expl("Why the landscape has ridges",
      "At ~12λ the wrapped-phase objective is riddled with near-equal minima (grating ambiguity); the blind grid-search picks the deepest, but structured errors shift which one wins. A near-flat baseline-scale gauge curve means the baseline length and the directional phase trade off — you cannot separate them from a fixed receiver without an independent observable."));
  },
};

// nearest-grid cost at (E,N) so 3D markers sit on the surface
function sampleCost(L, e, n) {
  const near = (arr, v) => { let bi = 0, bd = Infinity; for (let i = 0; i < arr.length; i++) { const dd = Math.abs(arr[i] - v); if (dd < bd) { bd = dd; bi = i; } } return bi; };
  const i = near(L.N, n), j = near(L.E, e);
  return (L.cost[i] && L.cost[i][j] != null) ? L.cost[i][j] : 0;
}

async function monteCarlo(ctx) {
  ctx.setStatus("Monte-Carlo…", true);
  const { job_id } = await ctx.API.mcStart(ctx.Store.get(), { ...P, trials: 100 });
  const poll = setInterval(async () => {
    const j = await ctx.API.job(job_id);
    ctx.setStatus(`Monte-Carlo ${(j.progress * 100).toFixed(0)}%`, true);
    if (j.status === "done") {
      clearInterval(poll); ctx.setStatus("ready");
      const grid = ctx.els.plotHost;
      let host = document.getElementById("loc-mc"); if (!host) host = makePlot(grid, "loc-mc", true);
      draw(host, [{ x: j.result.errors_m, type: "histogram", marker: { color: COL.b }, nbinsx: 24 }],
        baseLayout(`Monte-Carlo error — RMSE ${j.result.rmse_m.toFixed(1)} m · median ${j.result.median_m.toFixed(1)} m · p95 ${j.result.p95_m.toFixed(1)} m`,
          { xaxis: { title: "position error (m)", gridcolor: "#1b2836" }, yaxis: { title: "count", gridcolor: "#1b2836" } }));
    } else if (j.status === "error") { clearInterval(poll); ctx.setStatus("MC error"); }
  }, 400);
}
