import { el, clear, num, slider, segmented, metric, kv, h, note, expl } from "../ui.js";
import { addReflector, removeReflector, setReflectors, addReflectors } from "../scene.js";
import { draw, baseLayout, COL } from "../plot.js";

let level = 3, srcIdx = 0, plotKind = "sky";

export const multipathLab = {
  id: "multipath", name: "Multipath Simulator", icon: "⟋", tag: "phase errors",
  flagship: true, mode: "3d", rays: true, panelDynamic: true, params: {},
  legend: [{ c: "#5fd38a", t: "direct path" }, { c: "#f2a45b", t: "reflected" },
    { c: "#7aa2c4", t: "reflector" }, { c: "#ffd166", t: "source" }, { c: "#4fd1c5", t: "antenna" }],

  applyParams(p) { if (p.level != null) level = p.level; if (p.plotKind) plotKind = p.plotKind; },

  panel(ctx) {
    const { Store } = ctx; const s = Store.get(); const sel = Store.selection();
    const p = clear(ctx.els.params);
    p.append(el("div", { class: "lab-title", text: "Multipath & Phase-Error Simulator" }));
    p.append(el("div", { class: "lab-desc",
      text: "Direct + specular reflections via the image-source method. Watch inter-channel phase bias, the phasor sum, and the frequency-selective channel as geometry changes." }));

    p.append(h("Modelling level"));
    p.append(segmented([
      { label: "1 · Direct", value: 1 }, { label: "2 · +Ground", value: 2 },
      { label: "3 · +Reflectors", value: 3 }], level, (v) => { level = v; this.update(ctx); }));
    p.append(note("Level 1 = free-space direct; 2 = + a single specular reflector; 3 = all reflectors (first-order). Level 4 (diffuse scattering) is planned."));

    // probe source
    p.append(h("Source (probe)"));
    if (s.sources.length) {
      srcIdx = Math.min(srcIdx, s.sources.length - 1);
      const src = s.sources[srcIdx];
      const dd = el("select", {}, s.sources.map((x, i) =>
        el("option", { value: i, ...(i === srcIdx ? { selected: "" } : {}) }, [x.id])));
      dd.addEventListener("change", () => { srcIdx = +dd.value; this.panel(ctx); this.update(ctx); });
      p.append(el("div", { class: "field" }, [el("label", {}, ["Which"]), dd]));
      p.append(slider("Azimuth", { min: 0, max: 360, step: 1, value: src.az_deg, unit: "°" },
        (v) => { Store.patch(() => src.az_deg = v, "mp"); }));
      p.append(slider("Elevation", { min: 0, max: 45, step: 0.5, value: src.el_deg, unit: "°" },
        (v) => { Store.patch(() => src.el_deg = v, "mp"); }));
      p.append(slider("Range", { min: 1, max: 60, step: 0.5, value: src.range_m / 1000, unit: "km", fmt: (v) => (+v).toFixed(1) },
        (v) => { Store.patch(() => src.range_m = v * 1000, "mp"); }));
      p.append(el("button", { class: "btn sm", text: "▶ Sweep azimuth (animate)", onclick: () => animate(ctx, src) }));
    }

    // reflectors
    p.append(h("Reflectors", `${(s.reflectors || []).length}`));
    for (const r of (s.reflectors || [])) {
      const row = el("div", { class: "list-item" + (sel.kind === "reflector" && sel.id === r.id ? " sel" : "") }, [
        el("span", { class: "dot", style: "background:#7aa2c4" }),
        el("span", { class: "nm", text: `${r.id} · ${r.kind}` }),
        el("span", { class: "co" }, [el("span", { class: "xbtn", text: "✕", onclick: () => removeReflector(r.id) })]),
      ]);
      row.addEventListener("click", (e) => { if (!e.target.classList.contains("xbtn")) Store.select("reflector", r.id); });
      p.append(row);
    }
    p.append(el("div", { class: "row" }, [
      el("button", { class: "btn sm", text: "+ Wall", onclick: () => Store.select("reflector", addReflector("finite_plane").id) }),
      el("button", { class: "btn sm", text: "+ Ground", onclick: () => Store.select("reflector", addReflector("ground").id) }),
      el("button", { class: "btn sm", text: "+ Scatterer", onclick: () => Store.select("reflector", addReflector("point").id) }),
    ]));

    // WS1: import a real georeferenced 3D RF environment (OSM buildings + water)
    p.append(h("Real environment (georeferenced)"));
    const envBtns = el("div", { class: "row" }, [
      el("button", { class: "btn sm", text: "⤓ Load real Chicago", onclick: async () => {
        try {
          ctx.setStatus("importing OSM buildings…");
          const r = await ctx.API.environment({ key: "chicago_west_loop", max_buildings: 40, max_range_m: 600, max_reflectors: 48 });
          setReflectors(r.reflectors);
          ctx.setStatus(`loaded ${r.summary.building_facades} real building facades + ${r.summary.water} water`);
          this.update(ctx);
        } catch (e) { ctx.setStatus("env import failed: " + e.message); }
      } }),
      el("button", { class: "btn sm", text: "+ add to scene", onclick: async () => {
        try {
          const r = await ctx.API.environment({ key: "chicago_west_loop", max_buildings: 25, max_range_m: 500, max_reflectors: 30 });
          addReflectors(r.reflectors.filter((x) => !(s.reflectors || []).some((e2) => e2.id === x.id)));
          ctx.setStatus(`added ${r.summary.total} real reflectors`); this.update(ctx);
        } catch (e) { ctx.setStatus("env import failed: " + e.message); }
      } }),
    ]);
    p.append(envBtns);
    p.append(note("Real OpenStreetMap building footprints (ODbL) within ~600 m of the West-Loop receiver, as first-order specular concrete facades (illuminated faces only), plus the Lake Michigan water plane. A bounded, honest import — not a full-wave solver — and it works offline from bundled geodata."));

    if (sel.kind === "reflector") reflectorEditor(ctx, p, s.reflectors.find((x) => x.id === sel.id));

    p.append(h("Result view"));
    p.append(segmented([{ label: "Sky sweep", value: "sky" }, { label: "Freq resp", value: "freq" },
      { label: "Impulse", value: "impulse" }], plotKind, (v) => { plotKind = v; this.update(ctx); }));
  },

  onSelect(ctx) { this.panel(ctx); },

  async update(ctx) {
    const s = ctx.Store.get();
    const r = clear(ctx.els.results);
    if (!s.sources.length) { r.append(note("add a source to analyse multipath", true)); ctx.Three.setRays(null); return; }
    let ic, ic0 = null;
    try {
      ic = await ctx.API.interchannel(s, { source_index: srcIdx, level });
      // WS6: no-multipath baseline (level 1 = free-space direct) for the ablation delta
      if (level > 1) ic0 = await ctx.API.interchannel(s, { source_index: srcIdx, level: 1 });
    } catch (e) { r.append(note("error: " + e.message, true)); return; }
    // rays in 3D
    const src = s.sources[srcIdx];
    ctx.Three.setRays({ antenna: s.antennas[0].pos, az: src.az_deg, el: src.el_deg, paths: ic.paths });

    r.append(h("Inter-channel (vs RX1)"));
    const ref = ic.dphi_deg.length > 1 ? 1 : 0;
    const grid = [
      metric("Δφ RX" + (ref + 1), ic.dphi_deg[ref].toFixed(1) + "°", { sub: "inter-antenna phase", cls: "m-accent" }),
      metric("Amp ratio", ic.amp_ratio_db[ref].toFixed(2) + " dB", { sub: "RX" + (ref + 1) + "/RX1" }),
    ];
    if (ic0) {   // WS6: multipath-induced bias vs the no-multipath baseline
      let bias = ic.dphi_deg[ref] - ic0.dphi_deg[ref];
      bias = ((bias + 180) % 360 + 360) % 360 - 180;            // wrap to +/-180
      const dbias = ic.amp_ratio_db[ref] - ic0.amp_ratio_db[ref];
      const lamFrac = Math.abs(bias) / 360;                      // Δφ as a fraction of 2π
      grid.push(metric("Δφ from multipath", (bias >= 0 ? "+" : "") + bias.toFixed(2) + "°",
        { sub: "vs no-multipath baseline", cls: Math.abs(bias) > 5 ? "m-bad" : "m-good" }));
      grid.push(metric("Amp Δ from multipath", (dbias >= 0 ? "+" : "") + dbias.toFixed(2) + " dB",
        { sub: `phase bias ≈ ${(lamFrac).toFixed(3)}·2π` }));
    }
    r.append(el("div", { class: "metric-grid" }, grid));
    if (ic0) r.append(note("The 'from multipath' figures are this scene MINUS the Level-1 free-space baseline — the controlled no-multipath reference. A large Δφ with a small amplitude Δ is the signature that makes multipath hard to detect yet able to bias the RF-inferred bearing (the decoded ADS-B position is untouched)."));
    r.append(phasor(ic.paths));
    r.append(h("Paths", `${ic.paths.length}`));
    r.append(kv(ic.paths.map((pa) => [pa.kind + (pa.id ? " (" + pa.id + ")" : ""),
      `${pa.length_m.toFixed(1)} m · |${Math.hypot(pa.re, pa.im).toExponential(1)}|`])));

    // selectable compact plot
    const host = el("div", { style: "height:230px;margin-top:8px" }); r.append(host);
    if (plotKind === "sky") {
      const d = await ctx.API.sky(s, { level, el_deg: src.el_deg, range_m: src.range_m });
      draw(host, [
        { x: d.az, y: d.phase_bias_deg, name: "phase bias", line: { color: COL.bad, width: 2 } },
      ], baseLayout("Multipath phase bias vs azimuth", {
        xaxis: { title: "azimuth (°)", gridcolor: "#1b2836" }, yaxis: { title: "Δφ bias (°)", gridcolor: "#1b2836" } }));
    } else if (plotKind === "freq") {
      const d = await ctx.API.freqresp(s, { source_index: srcIdx, level, antenna_index: 0 });
      draw(host, [
        { x: d.freq_offset_hz.map((f) => f / 1e6), y: d.mag_db, line: { color: COL.a, width: 2 } },
      ], baseLayout("Channel |H(f)| (RX1)", {
        xaxis: { title: "freq offset (MHz)", gridcolor: "#1b2836" }, yaxis: { title: "mag (dB)", gridcolor: "#1b2836" } }));
    } else {
      const taps = ic.taps;
      draw(host, [{ x: taps.map((t) => t.excess_ns), y: taps.map((t) => t.amp),
        type: "bar", marker: { color: taps.map((t) => t.kind === "direct" ? COL.good : COL.warn) },
        width: taps.map(() => Math.max(5, Math.max(...taps.map((t) => t.excess_ns)) / 40)) }],
        baseLayout("Impulse response (excess delay)", {
          xaxis: { title: "excess delay (ns)", gridcolor: "#1b2836" }, yaxis: { title: "amplitude", gridcolor: "#1b2836" } }));
    }
    r.append(expl("What am I seeing?",
      "The phasor shows each propagation path as an arrow in the complex plane; their vector sum is the received channel. A weak reflection can rotate that sum substantially (phase bias) with little amplitude change — the physics behind the receiver-localization bias. The frequency-selective dips are where the path delays interfere destructively across the band."));
  },
};

function reflectorEditor(ctx, p, r) {
  if (!r) return;
  p.append(h("Edit " + r.id));
  const S = ctx.Store;
  if (r.kind !== "ground") {
    p.append(num("Center E", { value: r.center[0], step: 1 }, (v) => S.patch(() => r.center[0] = v, "mp")));
    p.append(num("Center N", { value: r.center[1], step: 1 }, (v) => S.patch(() => r.center[1] = v, "mp")));
    p.append(num("Center U", { value: r.center[2], step: 1 }, (v) => S.patch(() => r.center[2] = v, "mp")));
  } else {
    p.append(num("Ground z0", { value: r.z0, step: 0.5 }, (v) => S.patch(() => r.z0 = v, "mp")));
  }
  if (r.kind === "finite_plane" || r.kind === "wall" || r.kind === "rooftop") {
    p.append(num("Size w", { value: r.size[0], step: 2 }, (v) => S.patch(() => r.size[0] = v, "mp")));
    p.append(num("Size h", { value: r.size[1], step: 2 }, (v) => S.patch(() => r.size[1] = v, "mp")));
  }
  // Material: "custom" uses the sliders below; a named material computes Γ from a
  // physically-grounded Fresnel coefficient at the actual grazing angle.
  const MATS = [["custom", "Custom (sliders)"], ["water_fresh", "Water · fresh (Lake Michigan)"],
    ["water_sea", "Water · sea"], ["concrete", "Concrete"], ["soil", "Soil / ground"], ["metal", "Metal (~PEC)"]];
  const mat = r.material || "custom";
  const matSel = el("select", {}, MATS.map(([v, t]) =>
    el("option", { value: v, ...(v === mat ? { selected: "" } : {}) }, [t])));
  matSel.addEventListener("change", () => S.patch(() => { r.material = matSel.value; }, "mp"));
  p.append(el("div", { class: "field" }, [el("label", { text: "Material" }), matSel]));
  if (mat !== "custom") {
    p.append(segmented([{ label: "Vertical (ADS-B)", value: "V" }, { label: "Horizontal", value: "H" }],
      r.pol || "V", (v) => S.patch(() => r.pol = v, "mp")));
    p.append(note("Γ is computed from the Fresnel equations at the reflection's grazing angle — the |Γ|/phase sliders are inactive. ADS-B is vertically polarized; at grazing, water's pseudo-Brewster dip makes the V-pol bounce weaker than you'd expect."));
  } else {
    p.append(slider("|Γ| amplitude", { min: 0, max: 1, step: 0.01, value: r.gamma_amp },
      (v) => S.patch(() => r.gamma_amp = v, "mp")));
    p.append(slider("Γ phase", { min: 0, max: 360, step: 5, value: r.gamma_phase_deg, unit: "°" },
      (v) => S.patch(() => r.gamma_phase_deg = v, "mp")));
  }
  p.append(slider("Roughness σ", { min: 0, max: 0.2, step: 0.005, value: r.roughness_m, unit: "m", fmt: (v) => (+v).toFixed(3) },
    (v) => S.patch(() => r.roughness_m = v, "mp")));
}

// complex-plane phasor of the path contributions + their sum
function phasor(paths) {
  const size = 320, cx = size / 2, cy = 120, R = 92;
  const c = document.createElement("canvas"); c.width = size; c.height = 240;
  c.style.cssText = "width:100%;background:#0b1118;border:1px solid #1b2836;border-radius:9px;margin-top:6px";
  const g = c.getContext("2d");
  let mag = 0, sx = 0, sy = 0;
  for (const p of paths) { mag = Math.max(mag, Math.hypot(p.re, p.im)); }
  const sc = mag > 0 ? R / mag : 1;
  g.strokeStyle = "#1b2836"; g.beginPath(); g.moveTo(10, cy); g.lineTo(size - 10, cy); g.moveTo(cx, 20); g.lineTo(cx, cy + 100); g.stroke();
  g.fillStyle = "#6b7f93"; g.font = "10px monospace"; g.fillText("Re", size - 24, cy - 4); g.fillText("Im", cx + 4, 28);
  const cols = { direct: "#5fd38a", ground: "#f2a45b", point: "#7aa2c4", default: "#b07bff" };
  for (const p of paths) {
    const ex = cx + p.re * sc, ey = cy - p.im * sc;
    arrow(g, cx, cy, ex, ey, cols[p.kind] || cols.default, 1.5);
    sx += p.re; sy += p.im;
  }
  arrow(g, cx, cy, cx + sx * sc, cy - sy * sc, "#dbe6f0", 2.5);  // sum
  g.fillStyle = "#dbe6f0"; g.font = "11px monospace";
  g.fillText(`Σ ∠${(Math.atan2(sy, sx) * 180 / Math.PI).toFixed(1)}°`, 12, 232);
  return c;
}
function arrow(g, x0, y0, x1, y1, color, w) {
  g.strokeStyle = color; g.fillStyle = color; g.lineWidth = w;
  g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke();
  const a = Math.atan2(y1 - y0, x1 - x0), h = 6;
  g.beginPath(); g.moveTo(x1, y1);
  g.lineTo(x1 - h * Math.cos(a - 0.4), y1 - h * Math.sin(a - 0.4));
  g.lineTo(x1 - h * Math.cos(a + 0.4), y1 - h * Math.sin(a + 0.4));
  g.closePath(); g.fill();
}

let animTimer = null;
function animate(ctx, src) {
  if (animTimer) { clearInterval(animTimer); animTimer = null; return; }
  animTimer = setInterval(() => {
    ctx.Store.patch(() => src.az_deg = (src.az_deg + 2) % 360, "mp-anim");
  }, 60);
  setTimeout(() => { if (animTimer) { clearInterval(animTimer); animTimer = null; } }, 11000);
}
