import { el, clear, num, slider, segmented, metric, kv, h, note, expl } from "../ui.js";
import { groupColor, addAntenna, removeAntenna, ensureGroup } from "../scene.js";
import { makePlot, balloon3d } from "../plot.js";

let view = "geometry";

export const arrayLab = {
  id: "array", name: "Array Designer", icon: "⊹", tag: "3D geometry",
  flagship: true, mode: "3d", panelDynamic: true,
  legend: [{ c: "#4fd1c5", t: "antenna" }, { c: "#38506a", t: "baseline" },
    { c: "#ef6f6f", t: "E" }, { c: "#5fd38a", t: "N" }, { c: "#5aa9ff", t: "U" }],

  panel(ctx) {
    const { Store } = ctx;
    const s = Store.get(); const sel = Store.selection();
    const p = clear(ctx.els.params);
    p.append(el("div", { class: "lab-title", text: "Array Designer" }));
    p.append(el("div", { class: "lab-desc",
      text: "Drag elements in the 3D scene (shift-drag = vertical) or edit exact ENU coordinates. Geometry propagates to every other lab." }));

    p.append(h("View"));
    p.append(segmented([{ value: "geometry", label: "Geometry" }, { value: "factor", label: "Array factor (3D)" }], view,
      (v) => { view = v; applyView(ctx); this.update(ctx); }));

    // antenna list
    p.append(h("Antennas", `${s.antennas.length}`));
    for (const a of s.antennas) {
      const row = el("div", { class: "list-item" + (sel.kind === "antenna" && sel.id === a.id ? " sel" : "") }, [
        el("span", { class: "dot", style: `background:${groupColor(a.group)}` }),
        el("span", { class: "nm", text: a.id }),
        el("span", { class: "muted small", text: `(${a.pos.map((v) => v.toFixed(2)).join(", ")})` }),
        el("span", { class: "co" }, [
          el("span", { class: "xbtn", title: "select", text: "✎", onclick: () => Store.select("antenna", a.id) }),
          el("span", { class: "xbtn", text: "✕", onclick: () => { removeAntenna(a.id); } }),
        ]),
      ]);
      row.addEventListener("click", (e) => { if (!e.target.classList.contains("xbtn")) Store.select("antenna", a.id); });
      p.append(row);
    }
    p.append(el("button", { class: "btn sm", text: "+ Add antenna", onclick: () => { const a = addAntenna(); Store.select("antenna", a.id); } }));

    // selected-antenna editor
    if (sel.kind === "antenna") {
      const a = s.antennas.find((x) => x.id === sel.id);
      if (a) {
        const lam = ctx.lambda();
        p.append(h("Selected: " + a.id));
        p.append(num("East (m)", { value: a.pos[0], step: 0.01 }, (v) => patch(ctx, a, () => a.pos[0] = v)));
        p.append(num("North (m)", { value: a.pos[1], step: 0.01 }, (v) => patch(ctx, a, () => a.pos[1] = v)));
        p.append(num("Up (m)", { value: a.pos[2], step: 0.01 }, (v) => patch(ctx, a, () => a.pos[2] = v)));
        p.append(num("Dist from RX1 (λ)", { value: dlam(s, a, lam), step: 0.1 },
          (v) => patch(ctx, a, () => setSpacingLambda(s, a, v, lam))));
        const grpSel = el("select", {}, ["A", "B", "C", "D"].map((g) => el("option", { value: g, ...(g === a.group ? { selected: "" } : {}) }, [g])));
        grpSel.addEventListener("change", () => patch(ctx, a, () => { a.group = grpSel.value; ensureGroup(grpSel.value); }));
        const patSel = el("select", {}, [["isotropic", "Isotropic"], ["dipole_v", "Vertical dipole"], ["patch_up", "Upward patch"]]
          .map(([v, l]) => el("option", { value: v, ...(v === a.pattern ? { selected: "" } : {}) }, [l])));
        patSel.addEventListener("change", () => patch(ctx, a, () => a.pattern = patSel.value));
        p.append(el("div", { class: "field" }, [el("label", {}, ["Group"]), grpSel]));
        p.append(el("div", { class: "field" }, [el("label", {}, ["Pattern"]), patSel]));
        p.append(num("Coord σ (m)", { value: a.pos_sigma, step: 0.005 }, (v) => patch(ctx, a, () => a.pos_sigma = v)));
        p.append(el("div", { class: "field" }, [el("label", {}, ["Locked"]),
          toggle(a.locked, (v) => patch(ctx, a, () => a.locked = v))]));
        p.append(el("div", { class: "field" }, [el("label", {}, ["Enabled"]),
          toggle(a.enabled, (v) => patch(ctx, a, () => a.enabled = v))]));
      }
    }
    p.append(note("Groups share a colour; a coherent group is one clock/LO. Antennas in different groups are not phase-coherent."));
  },

  onSelect(ctx) { this.panel(ctx); },

  async update(ctx) {
    applyView(ctx);
    if (view === "factor") {
      try {
        const d = await ctx.API.beam(ctx.Store.get(), { array_factor: true });
        const grid = clear(ctx.els.plotHost);
        const host = makePlot(grid, "array-factor", true); host.classList.add("tall");
        balloon3d(host, { az: d.az2, el: d.el2, pdb: d.pattern2_db,
          title: `Array factor — ${d.n_elements}-element directivity (peak-normalised dB)` });
      } catch (e) { /* ignore; geometry metrics still render below */ }
    }
    const r = clear(ctx.els.results);
    let g;
    try { g = await ctx.API.geometry(ctx.Store.get()); } catch (e) { r.append(note("geometry error: " + e.message, true)); return; }
    r.append(h("Live geometry"));
    const grat = g.longest_baseline;
    r.append(el("div", { class: "metric-grid" }, [
      metric("Aperture", g.physical_aperture_m.toFixed(2) + " m", { sub: g.electrical_aperture_lambda.toFixed(1) + " λ", cls: "m-accent" }),
      metric("Meas. rank", String(g.measurement_rank), { sub: ["—", "line", "planar", "3-D"][g.measurement_rank] || "", cls: g.measurement_rank >= 2 ? "m-good" : "m-warn" }),
      metric("Spatial DOF", String(g.spatial_dof), { sub: "largest coherent grp − 1" }),
      metric("Grating Δ", grat.spacing_deg_broadside.toFixed(1) + "°", { sub: grat.n_grating + " lobes", cls: grat.n_grating > 6 ? "m-warn" : "m-good" }),
    ]));
    r.append(h("Baselines", `${g.n_baselines}`));
    r.append(kv(g.baseline_lengths_m.map((L, i) =>
      [`#${i + 1}`, `${L.toFixed(3)} m   ${g.baseline_lengths_lambda[i]} λ`])));
    r.append(h("Coherent groups"));
    r.append(kv(Object.entries(g.group_sizes).map(([k, v]) => [`group ${k}`, `${v} el`])));
    r.append(expl("Why aperture & rank matter",
      "A longer baseline resolves bearing more finely but aliases into more grating lobes; measurement rank is how many independent spatial dimensions the array sees (1 = collinear, 2 = planar, 3 = non-coplanar → elevation). Spatial DOF bounds how many interferers a coherent group can null."));
  },
};

// swap the main viz between the Three.js geometry scene and the array-factor balloon
function applyView(ctx) {
  const geom = view === "geometry";
  ctx.els.threeHost.classList.toggle("hidden", !geom);
  ctx.els.plotHost.classList.toggle("hidden", geom);
  for (const id of ["viz-tools", "viz-hint", "viz-badge"]) {
    const n = document.getElementById(id); if (n) n.classList.toggle("hidden", !geom);
  }
}

function patch(ctx, a, fn) { ctx.Store.patch(fn, "antenna-edit"); }
function toggle(val, onChange) {
  const b = el("button", { class: "btn sm", text: val ? "on" : "off" });
  b.addEventListener("click", () => { val = !val; b.textContent = val ? "on" : "off"; onChange(val); });
  return b;
}
function dlam(s, a, lam) {
  const r1 = s.antennas[0];
  return Math.hypot(a.pos[0] - r1.pos[0], a.pos[1] - r1.pos[1], a.pos[2] - r1.pos[2]) / lam;
}
function setSpacingLambda(s, a, v, lam) {
  const r1 = s.antennas[0]; if (a === r1) return;
  const d = [a.pos[0] - r1.pos[0], a.pos[1] - r1.pos[1], a.pos[2] - r1.pos[2]];
  const cur = Math.hypot(...d) || 1;
  const k = (v * lam) / cur;
  a.pos = [r1.pos[0] + d[0] * k, r1.pos[1] + d[1] * k, r1.pos[2] + d[2] * k];
}
