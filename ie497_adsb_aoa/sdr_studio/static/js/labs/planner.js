import { el, clear, metric, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, COL } from "../plot.js";

let presetList = null;
let selected = new Set(["adsb_pair", "noncoplanar4", "l_array"]);
let nAircraft = 60;

export const plannerLab = {
  id: "planner", name: "Experiment Planner", icon: "⌖", tag: "hardware",
  mode: "plots", params: {},

  async panel(ctx) {
    const p = clear(ctx.els.params);
    p.append(el("div", { class: "lab-title", text: "Hardware Experiment Planner" }));
    p.append(el("div", { class: "lab-desc", text: "Compare candidate array geometries under identical traffic: aperture, measurement rank, grating ambiguity, conditioning and simulated receiver-localization error. Pick the array to build next." }));
    if (!presetList) { try { presetList = (await ctx.API.presets()).presets; } catch (e) {} }
    p.append(h("Candidate arrays", `${selected.size} selected`));
    for (const pr of (presetList || [])) {
      const on = selected.has(pr.key);
      const b = el("button", { class: "btn sm" + (on ? " on" : ""), text: (on ? "✓ " : "") + shortName(pr.name), style: "margin:2px 3px 2px 0" });
      b.addEventListener("click", () => { on ? selected.delete(pr.key) : selected.add(pr.key); this.panel(ctx); this.update(ctx); });
      p.append(b);
    }
    p.append(h("Traffic"));
    p.append(el("div", { class: "field" }, [el("label", {}, ["Aircraft"]),
      (() => { const i = el("input", { type: "range", min: 20, max: 160, step: 10, value: nAircraft }); i.addEventListener("input", () => { nAircraft = +i.value; this.update(ctx); }); return i; })()]));
    p.append(note("Each candidate is scored on the SAME synthetic traffic, so differences are geometry, not luck. Localization error is a single blind fix (structured errors off) — a relative yardstick, not an absolute spec."));
  },

  async update(ctx) {
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    const keys = [...selected];
    if (!keys.length) { res.append(note("select at least one candidate array", true)); return; }
    ctx.setStatus("scoring candidates…", true);
    let rows;
    try {
      rows = await Promise.all(keys.map(async (k) => {
        const scene = (await ctx.API.preset(k)).scene;
        const [g, o, loc] = await Promise.all([
          ctx.API.geometry(scene),
          ctx.API.observability(scene, { n_aircraft: nAircraft }),
          ctx.API.localize(scene, { n_aircraft: nAircraft, landscape: false, prior_half_m: 400, true_E: 30, true_N: -20, struct_amp_deg: 0 }),
        ]);
        return { k, name: shortName(scene.name), g, o, loc };
      }));
    } catch (e) { res.append(note("error: " + e.message, true)); ctx.setStatus("ready"); return; }
    ctx.setStatus("ready");

    const names = rows.map((r) => r.name);
    const bar = (host, title, vals, color, ytitle, logy) => draw(host, [{ x: names, y: vals, type: "bar", marker: { color } }],
      baseLayout(title, { xaxis: { gridcolor: "#1b2836", tickangle: -20, automargin: true }, yaxis: { title: ytitle, gridcolor: "#1b2836", type: logy ? "log" : "linear" } }));
    bar(makePlot(grid, "pl-ap", false), "Electrical aperture (λ)", rows.map((r) => r.g.electrical_aperture_lambda), COL.a, "λ");
    bar(makePlot(grid, "pl-cond", false), "Condition number (lower = better)", rows.map((r) => r.o.condition_number), COL.warn, "cond", true);
    bar(makePlot(grid, "pl-err", false), "Localization error (m)", rows.map((r) => r.loc.error_m), COL.b, "m");
    bar(makePlot(grid, "pl-grat", false), "Grating spacing (°, larger = fewer aliases)", rows.map((r) => r.g.longest_baseline.spacing_deg_broadside), COL.good, "°");

    // ranked table
    res.append(h("Scorecard"));
    const tbl = el("table", { class: "kv" });
    tbl.append(el("tr", {}, [el("td", { class: "k", text: "array" }), el("td", { class: "v", text: "λ · rank" }), el("td", { class: "v", text: "cond" }), el("td", { class: "v", text: "err" })]));
    rows.slice().sort((a, b) => a.loc.error_m - b.loc.error_m).forEach((r) => {
      const tr = el("tr", {}, [
        el("td", { class: "k", text: r.name }),
        el("td", { class: "v", text: `${r.g.electrical_aperture_lambda.toFixed(1)} · r${r.g.measurement_rank}` }),
        el("td", { class: "v", text: fmtCond(r.o.condition_number) }),
        el("td", { class: "v " + (r.loc.error_m < 60 ? "m-good" : r.loc.error_m < 150 ? "m-warn" : "m-bad"), text: r.loc.error_m.toFixed(0) + "m" }),
      ]);
      tr.style.cursor = "pointer";
      tr.addEventListener("click", () => { const s = document.getElementById("preset-select"); s.value = r.k; s.dispatchEvent(new Event("change")); ctx.setStatus(`loaded ${r.name} into the scene`); });
      tbl.append(tr);
    });
    res.append(tbl);
    const best = rows.slice().sort((a, b) => a.loc.error_m - b.loc.error_m)[0];
    res.append(el("div", { class: "metric-grid", style: "margin-top:9px" }, [
      metric("Best candidate", best.name, { cls: "m-good", sub: `${best.loc.error_m.toFixed(0)} m` }),
      metric("Rank gained", rows.some((r) => r.g.measurement_rank >= 3) ? "3-D ✓" : "≤ planar", { sub: "elevation obs." }),
    ]));
    res.append(note("Click a scorecard row to load that array into every lab.", false));
    res.append(expl("Reading the comparison",
      "A longer aperture sharpens bearing but adds grating lobes (smaller spacing). A non-coplanar array lifts the measurement rank to 3 (elevation) and usually drops the condition number — the single most effective hardware change for breaking the receiver-localization gauge. Lower localization error is better, but treat it as relative: it is one blind fix on shared synthetic traffic."));
  },
};

function shortName(n) { return n.replace(/\s*\(.*\)\s*/, "").replace("Four-element", "4-el").replace("Three-element", "3-el").replace("coherent pair", "pair").trim(); }
function fmtCond(c) { return c > 1e4 ? c.toExponential(1) : c.toFixed(0); }
