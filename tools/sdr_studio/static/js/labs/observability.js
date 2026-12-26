import { el, clear, slider, segmented, metric, kv, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, surface3d, COL } from "../plot.js";

const P = { n_aircraft: 60, az_lo: 200, az_hi: 320, el_hi: 15, range_km_hi: 45, phase_noise_deg: 8 };
let view = "svd";

export const observabilityLab = {
  id: "observability", name: "Observability", icon: "∿", tag: "identifiability",
  mode: "plots", params: P,

  applyParams(pp) { if (pp.view) view = pp.view; },

  panel(ctx) {
    const p = clear(ctx.els.params);
    p.append(el("div", { class: "lab-title", text: "Observability & Integrity" }));
    p.append(el("div", { class: "lab-desc", text: "The measurement Jacobian's SVD: conditioning, weak/gauge directions and parameter correlation for the current array + traffic. Change the array (or add a vertical baseline) and watch identifiability change." }));
    p.append(h("View"));
    p.append(segmented([{ value: "svd", label: "SVD / correlation" }, { value: "3d", label: "3D terrain" }], view,
      (v) => { view = v; this.update(ctx); }));
    const sl = (k, label, o) => p.append(slider(label, { ...o, value: P[k] }, (v) => { P[k] = v; this.update(ctx); }));
    p.append(h("Traffic"));
    sl("n_aircraft", "Aircraft", { min: 8, max: 160, step: 2 });
    sl("az_lo", "Az from", { min: 0, max: 360, step: 5, unit: "°" });
    sl("az_hi", "Az to", { min: 0, max: 360, step: 5, unit: "°" });
    sl("el_hi", "Max elevation", { min: 3, max: 40, step: 1, unit: "°" });
    sl("phase_noise_deg", "Phase noise", { min: 1, max: 30, step: 1, unit: "°" });
    p.append(note("Parameters: receiver E,N · baseline length scale · directional phase (cos,sin). A small singular value is a weakly-observable / gauge direction. Try the collinear preset (bad) vs the non-coplanar preset (better)."));
  },

  async update(ctx) {
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    let d;
    try { d = await ctx.API.observability(ctx.Store.get(), P); }
    catch (e) { res.append(note("error: " + e.message, true)); return; }

    if (view === "3d") {
      // the objective terrain the Jacobian linearises — a flat valley floor IS the gauge
      try {
        const loc = await ctx.API.localize(ctx.Store.get(), { ...P, el_lo: 1, range_km_lo: 8, true_E: 0, true_N: 0, phase_noise_deg: P.phase_noise_deg, prior_half_m: 400, landscape: true, grid_n: 41 });
        const L = loc.landscape;
        const host = makePlot(grid, "obs-terrain", true); host.classList.add("tall");
        surface3d(host, { x: L.E, y: L.N, z: L.cost, colorscale: "Viridis", reverse: true,
          title: "Objective terrain — a flat/elongated valley is a weak (gauge) direction",
          xlabel: "receiver E (m)", ylabel: "receiver N (m)", zlabel: "cost" });
      } catch (e) { res.append(note("terrain error: " + e.message, true)); }
      this.metrics(ctx, res, d);
      return;
    }

    // singular values (log)
    const sv = makePlot(grid, "obs-sv", true);
    draw(sv, [{ x: d.param_names.map((_, i) => "σ" + (i + 1)), y: d.singular_values, type: "bar",
      marker: { color: d.singular_values.map((v) => v < 1e-3 * d.singular_values[0] ? COL.bad : COL.a) } }],
      baseLayout("Singular values (measurement sensitivity)", { yaxis: { type: "log", title: "σ (log)", gridcolor: "#1b2836" }, xaxis: { gridcolor: "#1b2836" } }));
    // correlation heatmap
    const cm = makePlot(grid, "obs-corr", false);
    draw(cm, [{ type: "heatmap", z: d.correlation_matrix, x: d.param_names, y: d.param_names,
      colorscale: "RdBu", zmin: -1, zmax: 1, showscale: true, colorbar: { tickfont: { color: "#9fb2c4", size: 9 }, len: 0.8 } }],
      baseLayout("Parameter correlation", { xaxis: { gridcolor: "#1b2836", tickangle: -30 }, yaxis: { gridcolor: "#1b2836" } }));
    // weak-direction loadings
    const wd = makePlot(grid, "obs-weak", false);
    const wl = d.weakest_loading;
    draw(wd, [{ x: wl.map((w) => Math.abs(w[1])), y: wl.map((w) => w[0]), type: "bar", orientation: "h",
      marker: { color: COL.warn } }],
      baseLayout("Weakest direction (gauge) loadings", { xaxis: { title: "|loading|", gridcolor: "#1b2836" }, yaxis: { gridcolor: "#1b2836", automargin: true } }));

    this.metrics(ctx, res, d);
  },

  metrics(ctx, res, d) {
    const wl = d.weakest_loading;
    res.append(h("Conditioning"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Condition #", fmtCond(d.condition_number), { cls: d.condition_number > 1e4 ? "m-bad" : d.condition_number > 1e2 ? "m-warn" : "m-good" }),
      metric("Near-gauge dirs", String(d.near_gauge_freedoms), { sub: "weakly observable", cls: d.near_gauge_freedoms > 0 ? "m-warn" : "m-good" }),
    ]));
    res.append(h("Dominant gauge"));
    res.append(kv(wl.slice(0, 3).map((w) => [w[0], w[1].toFixed(3)])));
    const topTwo = wl.slice(0, 2).map((w) => w[0]);
    if (topTwo.includes("baseline_scale") && topTwo.some((t) => t.startsWith("dir_phase")))
      res.append(note("The weak direction mixes baseline length with the directional phase — the exact gauge the ADS-B campaign hit. A receiver-fixed calibration cannot separate them; an independent observable (non-coplanar baseline, group delay) is required.", true));
    res.append(expl("Reading the SVD",
      "Each singular value is how strongly one combination of parameters shows up in the measurements. A value far below the largest means that combination is nearly invisible to the data — adding more aircraft (more rows) does not lift it, because it is a structural (gauge) degeneracy, not a noise-averaging problem."));
  },
};
function fmtCond(c) { return c > 1e4 ? c.toExponential(1) : c.toFixed(0); }
