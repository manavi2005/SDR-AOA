import { el, clear, slider, segmented, metric, h, note, expl } from "../ui.js";
import { addSource } from "../scene.js";
import { draw, baseLayout, makePlot, balloon3d, COL } from "../plot.js";

let method = "mvdr", desired = 0, interferers = new Set(), elCut = 5, empirical = false, view = "2d";

export const beamformingLab = {
  id: "beamforming", name: "Beamforming Lab", icon: "⊼", tag: "spatial filtering",
  mode: "plots", panelDynamic: true, params: {},

  applyParams(p) {
    if (p.view) view = p.view;
    if (p.method) method = p.method;
    if (p.desired != null) desired = p.desired;
  },

  panel(ctx) {
    const s = ctx.Store.get();
    const p = clear(ctx.els.params);
    p.append(el("div", { class: "lab-title", text: "Beamforming Laboratory" }));
    p.append(el("div", { class: "lab-desc", text: "Beam patterns, nulls and output SINR for the shared array. Place a desired source and interferers, compare conventional and adaptive methods." }));

    p.append(h("View"));
    p.append(segmented([{ value: "2d", label: "2D polar + cut" }, { value: "3d", label: "3D balloon" }], view,
      (v) => { view = v; this.update(ctx); }));

    p.append(h("Method"));
    p.append(segmented([["das", "DAS"], ["mrc", "MRC"], ["mvdr", "MVDR"], ["zf", "ZF"], ["egc", "EGC"], ["mpdr", "MPDR"]]
      .map(([v, l]) => ({ value: v, label: l })), method, (v) => { method = v; this.update(ctx); }));

    if (!s.sources.length) { p.append(note("add at least one source", true)); return; }
    desired = Math.min(desired, s.sources.length - 1);
    p.append(h("Desired source"));
    const dd = el("select", {}, s.sources.map((x, i) => el("option", { value: i, ...(i === desired ? { selected: "" } : {}) }, [`${x.id} · ${x.az_deg.toFixed(0)}°/${x.el_deg.toFixed(0)}°`])));
    dd.addEventListener("change", () => { desired = +dd.value; interferers.delete(desired); this.update(ctx); });
    p.append(el("div", { class: "field" }, [el("label", {}, ["Desired"]), dd]));

    p.append(h("Interferers"));
    s.sources.forEach((x, i) => {
      if (i === desired) return;
      const on = interferers.has(i);
      const b = el("button", { class: "btn sm" + (on ? " on" : ""), text: `${on ? "✓ " : ""}${x.id} @ ${x.az_deg.toFixed(0)}°` });
      b.addEventListener("click", () => { on ? interferers.delete(i) : interferers.add(i); this.panel(ctx); this.update(ctx); });
      p.append(b);
    });
    p.append(el("div", { class: "row" }, [
      el("button", { class: "btn sm", text: "+ Interferer", onclick: () => { const ns = addSource(); ns.az_deg = 210; ns.power_dbm = -55; } })]));

    p.append(h("Options"));
    p.append(slider("Elevation cut", { min: 0, max: 30, step: 1, value: elCut, unit: "°" }, (v) => { elCut = v; this.update(ctx); }));
    const et = el("button", { class: "btn sm" + (empirical ? " on" : ""), text: empirical ? "empirical steering: on" : "empirical steering: off" });
    et.addEventListener("click", () => { empirical = !empirical; et.className = "btn sm" + (empirical ? " on" : ""); et.textContent = "empirical steering: " + (empirical ? "on" : "off"); this.update(ctx); });
    p.append(et);
    p.append(note("Empirical steering uses the multipath-distorted channel instead of the ideal geometric steering vector — compare how mismatch degrades the null."));
  },

  async update(ctx) {
    const s = ctx.Store.get();
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    if (!s.sources.length) return;
    let d;
    try { d = await ctx.API.beam(s, { method, desired_idx: desired, interferer_idx: [...interferers], el_deg: elCut, empirical, level: 3, want_3d: view === "3d" }); }
    catch (e) { res.append(note("error: " + e.message, true)); return; }

    if (view === "3d" && d.pattern2_db) {
      balloon(grid, d, method, s);
    } else {
      // polar
      const polar = makePlot(grid, "bf-polar", true);
      const r = d.pattern_db.map((v) => Math.max(v, -40) + 40);
      draw(polar, [{ type: "scatterpolar", mode: "lines", theta: d.az, r, line: { color: COL.a, width: 2 }, fill: "toself", fillcolor: "rgba(79,209,197,0.12)" }],
        { ...baseLayout(`Beam pattern — ${method.toUpperCase()} (el ${elCut}°)`), polar: {
          bgcolor: "rgba(0,0,0,0)", radialaxis: { range: [0, 40], tickvals: [0, 10, 20, 30, 40], ticktext: ["-40", "-30", "-20", "-10", "0"], gridcolor: "#1b2836", tickfont: { color: "#6b7f93", size: 9 } },
          angularaxis: { rotation: 90, direction: "clockwise", gridcolor: "#1b2836", tickfont: { color: "#9fb2c4", size: 9 } } } });
      markAngles(polar, s, desired, [...interferers]);
      // linear cut
      const lin = makePlot(grid, "bf-lin", true);
      const traces = [{ x: d.az, y: d.pattern_db, line: { color: COL.a, width: 2 }, name: "pattern" }];
      draw(lin, traces, baseLayout("Azimuth cut (dB)", { xaxis: { title: "azimuth (°)", gridcolor: "#1b2836" }, yaxis: { title: "gain (dB)", range: [-45, 2], gridcolor: "#1b2836" },
        shapes: angleLines(s, desired, [...interferers]) }));
    }

    // metrics
    const m = d.metrics;
    res.append(h("Metrics"));
    const nulls = Object.entries(m.null_depth_db);
    res.append(el("div", { class: "metric-grid" }, [
      metric("Output SINR", m.output_sinr_db.toFixed(1) + " dB", { cls: "m-good" }),
      metric("White-noise gain", m.white_noise_gain_db.toFixed(1) + " dB", { sub: "array gain " + m.array_gain_db.toFixed(1) }),
    ]));
    if (nulls.length) {
      res.append(h("Null depth vs desired"));
      res.append(el("div", { class: "metric-grid" }, nulls.map(([k, v]) =>
        metric(k, v.toFixed(1) + " dB", { cls: v < -20 ? "m-good" : v < -6 ? "m-warn" : "m-bad" }))));
    }
    res.append(expl("DAS vs MRC vs MVDR vs ZF",
      "DAS/MRC maximise signal but place no deliberate null. ZF forces an exact null on each interferer (needs DOF ≥ #interferers). MVDR minimises total output power subject to a distortionless desired response — it approaches ZF only as interference dominates the noise; at finite INR it trades a little leakage for white-noise gain. With a 2-element array you have exactly one spatial DOF — one null."));
  },
};

// ---- 3D directivity balloon (az × el, upper hemisphere) ------------------- //
function balloon(grid, d, method, s) {
  const host = makePlot(grid, "bf-balloon", true); host.classList.add("tall");
  const rays = [];
  if (s && s.sources[desired]) rays.push({ az: s.sources[desired].az_deg, el: s.sources[desired].el_deg, color: COL.src, label: "desired" });
  for (const i of interferers) if (s.sources[i]) rays.push({ az: s.sources[i].az_deg, el: s.sources[i].el_deg, color: COL.bad, label: "interf" });
  balloon3d(host, { az: d.az2, el: d.el2, pdb: d.pattern2_db, rays,
    title: `3-D directivity — ${method.toUpperCase()} (peak-normalised dB)` });
}

function markAngles(host, s, di, inter) {
  const th = [s.sources[di].az_deg], rr = [40], col = [COL.src], txt = ["desired"];
  for (const i of inter) { th.push(s.sources[i].az_deg); rr.push(40); col.push(COL.bad); txt.push("interf"); }
  Plotly.addTraces(host, [{ type: "scatterpolar", mode: "markers", theta: th, r: rr,
    marker: { color: col, size: 9, symbol: "triangle-down" }, hovertext: txt }]).catch(() => {});
}
function angleLines(s, di, inter) {
  const shapes = [{ type: "line", x0: s.sources[di].az_deg, x1: s.sources[di].az_deg, y0: -45, y1: 2, line: { color: COL.src, width: 1, dash: "dot" } }];
  for (const i of inter) shapes.push({ type: "line", x0: s.sources[i].az_deg, x1: s.sources[i].az_deg, y0: -45, y1: 2, line: { color: COL.bad, width: 1, dash: "dot" } });
  return shapes;
}
