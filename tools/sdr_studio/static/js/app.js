import { API } from "./api.js";
import { Store, lambda } from "./scene.js";
import * as Three from "./three_scene.js";
import { LABS } from "./labs/registry.js";
import { el, clear } from "./ui.js";

const $ = (id) => document.getElementById(id);
let active = null;
let debounceTimer = null;

const ctx = {
  API, Store, Three,
  els: { params: $("panel-params"), results: $("panel-results"),
         plotHost: $("plot-host"), threeHost: $("three-host"), overlay: $("viz-badge") },
  setStatus(msg, busy) {
    $("status").innerHTML = (busy ? '<span class="spin"></span>' : "") + msg;
  },
  lambda,
  handoff: null,
  refresh() { if (active?.update) active.update(ctx); },
};

// Labs that are fully static (read precomputed data/*.json, no Python engine).
// When the engine is unreachable the Studio runs as a static site with these only.
const STATIC_SAFE = new Set(["explorer", "discoveries", "metrology", "infouniverse", "atlas",
  "wavephysics", "observatory_game", "detective", "tours",
  "ambiguity", "failureatlas", "trace", "cathedral", "antenna3d", "invsky", "insidesignal", "infocosmos", "detectivegame"]);

// Sidebar grouping. A lab may set its own `section`; otherwise this map applies.
const SECTION = {
  explorer: "OBSERVE", metrology: "INSTRUMENT", infouniverse: "INSTRUMENT",
  array: "DESIGN", beamforming: "DESIGN", multipath: "DESIGN",
  localization: "ANALYZE", observability: "ANALYZE", waveform: "ANALYZE",
  weaksignal: "ANALYZE", planner: "ANALYZE",
  discoveries: "LEARN", atlas: "LEARN", detective: "LEARN", tours: "LEARN",
  observatory_game: "DESIGN", wavephysics: "DESIGN",
};

async function boot() {
  // Probe the engine once. If /api is absent (static hosting), degrade gracefully
  // to the two static labs instead of crashing the whole boot.
  let presets = null, engineOK = true;
  try { ({ presets } = await API.presets()); }
  catch (e) { engineOK = false; }
  ctx.engineOK = engineOK;
  if (!engineOK) document.body.classList.add("static-mode");

  const sel = $("preset-select");
  if (engineOK) {
    for (const p of presets) sel.append(el("option", { value: p.key }, [p.name]));
    sel.value = "adsb_pair";
    sel.addEventListener("change", () => loadPreset(sel.value));
  }

  // 3D
  Three.init(ctx.els.threeHost, {
    onSelect: (kind, id) => { Store.select(kind, id); },
    onDrag: (kind, id, d) => applyDrag(kind, id, d),
  });

  // sidebar nav — every lab with the engine; only static-safe labs offline.
  // grouped into sections with headers.
  const nav = $("labnav");
  const labsToShow = engineOK ? LABS : LABS.filter((l) => STATIC_SAFE.has(l.id));
  let curSection = null;
  for (const lab of labsToShow) {
    const sect = lab.section || SECTION[lab.id] || "";
    if (sect !== curSection) { curSection = sect; if (sect) nav.append(el("div", { class: "nav-sect", text: sect })); }
    const item = el("div", { class: "navitem" + (lab.flagship ? " flagship" : "") }, [
      el("span", { class: "ic", text: lab.icon }),
      el("div", {}, [el("div", { class: "nm", text: lab.name }),
                     el("div", { class: "dsc", text: lab.tag })]),
    ]);
    item.addEventListener("click", () => activate(lab.id));
    item.dataset.lab = lab.id; nav.append(item);
  }

  // topbar (scene controls are engine-only; attach them only when the engine is up)
  if (engineOK) {
    $("btn-reset").addEventListener("click", () => loadPreset($("preset-select").value));
    $("carrier-mhz").addEventListener("change", (e) => Store.patch((s) => s.carrier_hz = parseFloat(e.target.value) * 1e6, "carrier"));
    $("fs-mhz").addEventListener("change", (e) => Store.patch((s) => s.sample_rate_hz = parseFloat(e.target.value) * 1e6, "fs"));
    $("seed").addEventListener("change", (e) => Store.patch((s) => s.seed = parseInt(e.target.value) || 0, "seed"));
    $("btn-save").addEventListener("click", saveExperiment);
    $("exp-load").addEventListener("change", (e) => e.target.value && loadExperiment(e.target.value));
    refreshExperimentList();
  }
  $("btn-export").addEventListener("click", exportJSON);
  $("btn-recenter").addEventListener("click", () => Three.frame());
  // immersive fullscreen (spec 3): expand the viz pane, dispatch resize so plots/3D reflow
  const fsBtn = $("btn-fullscreen"), viz = $("viz");
  const toggleFS = () => {
    const on = viz.classList.toggle("fs");
    fsBtn.classList.toggle("fs-on", on);
    fsBtn.textContent = on ? "⛶ Exit" : "⛶ Immersive";
    requestAnimationFrame(() => { window.dispatchEvent(new Event("resize")); try { Three.frame(); } catch (e) {} });
  };
  fsBtn && fsBtn.addEventListener("click", toggleFS);
  window.addEventListener("keydown", (e) => { if (e.key === "Escape" && viz.classList.contains("fs")) toggleFS(); });

  // react to every scene change
  Store.subscribe((s, origin) => onSceneChange(s, origin));

  if (engineOK) {
    await loadPreset("adsb_pair");
    activate(LABS[0].id);
  } else {
    // static mode: no antenna scene — open straight into the research Explorer
    const summ = $("scene-summary"); if (summ) summ.textContent = "static mode";
    ctx.setStatus("static mode · research views");
    activate("explorer");
  }
}

function onSceneChange(s, origin) {
  if (!s) return;
  // topbar mirrors
  $("scene-name").textContent = s.name;
  $("carrier-mhz").value = (s.carrier_hz / 1e6).toFixed(2);
  $("fs-mhz").value = (s.sample_rate_hz / 1e6).toFixed(2);
  $("seed").value = s.seed;
  // 3D (cheap, immediate)
  Three.render(s, Store.selection());
  // geometry summary (cheap API) → sidebar foot + 3D overlay badge
  API.geometry(s).then((g) => {
    const summ = `${g.n_antennas} ant · ${g.physical_aperture_m.toFixed(2)} m (${(g.electrical_aperture_lambda).toFixed(1)}λ) · rank ${g.measurement_rank}`;
    $("scene-summary").textContent = summ;
    if (active?.mode !== "plots") {
      const info = `${g.n_antennas} antennas · ${g.physical_aperture_m.toFixed(2)} m aperture ` +
        `(${g.electrical_aperture_lambda.toFixed(1)} λ) · rank ${g.measurement_rank}`;
      $("viz-badge").innerHTML = badgeHTML(s.name, info, active?.legend);
    }
  }).catch(() => {});
  // active lab (debounced for API-heavy labs; selection re-renders panel only)
  if (origin === "selection") { active?.onSelect?.(ctx); return; }
  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => ctx.refresh(), 140);
  if (active?.panelDynamic) active.panel(ctx);  // some panels list scene objects
}

function applyDrag(kind, id, d) {
  Store.patch((s) => {
    if (kind === "antenna") {
      const a = s.antennas.find((x) => x.id === id); if (!a) return;
      if (d.e !== undefined) { a.pos[0] = round(d.e); a.pos[1] = round(d.n); }
      if (d.up !== undefined) a.pos[2] = round(d.up);
    } else if (kind === "reflector") {
      const r = s.reflectors.find((x) => x.id === id); if (!r) return;
      if (d.e !== undefined) { r.center[0] = round(d.e); r.center[1] = round(d.n); }
      if (d.up !== undefined) r.center[2] = round(d.up);
    } else if (kind === "source") {
      const sc = s.sources.find((x) => x.id === id); if (!sc) return;
      if (d.az_deg !== undefined) { sc.az_deg = round(d.az_deg, 1); sc.el_deg = round(d.el_deg, 1); }
    }
  }, "drag");
}
const round = (v, p = 3) => Math.round(v * 10 ** p) / 10 ** p;

async function loadPreset(key) {
  ctx.setStatus("loading preset…", true);
  const { scene } = await API.preset(key);
  Store.set(scene, "preset");
  Store.clearSelect();
  requestAnimationFrame(() => Three.frame());   // defer until layout settles
  ctx.setStatus("ready");
}

function activate(id) {
  if (active?.deactivate && active.id !== id) { try { active.deactivate(); } catch (e) {} }
  active = LABS.find((l) => l.id === id);
  // apply any pending Atlas hand-off (preset is set separately) before building
  if (ctx.handoff && ctx.handoff.lab === id && active.applyParams) {
    try { active.applyParams(ctx.handoff.params || {}); } catch (e) {}
  }
  if (ctx.handoff && ctx.handoff.lab === id) ctx.handoff = null;
  for (const n of document.querySelectorAll(".navitem")) n.classList.toggle("active", n.dataset.lab === id);
  // viz mode
  const mode = active.mode || "3d";
  const is3d = mode !== "plots";
  ctx.els.threeHost.classList.toggle("hidden", !is3d);
  ctx.els.plotHost.classList.toggle("hidden", is3d);
  $("viz-tools").classList.toggle("hidden", !is3d);
  $("viz-hint").classList.toggle("hidden", !is3d);
  $("viz-badge").classList.toggle("hidden", !is3d);
  Three.showRays(!!active.rays);
  if (!is3d) Three.setRays(null);
  clear(ctx.els.params); clear(ctx.els.results);
  if (!is3d) clear(ctx.els.plotHost);
  active.panel(ctx);
  ctx.refresh();
  if (is3d) {
    $("viz-badge").innerHTML = badgeHTML(Store.get()?.name || active.name, $("scene-summary")?.textContent || "", active.legend);
    requestAnimationFrame(() => Three.frame());
  }
}

function badgeHTML(name, info, legend) {
  let html = `<b>${name}</b><br>${info}`;
  if (legend && legend.length) {
    html += `<div style="margin-top:6px">` + legend.map((l) =>
      `<span class="legend-chip"><i style="background:${l.c}"></i>${l.t}</span>`).join("") + `</div>`;
  }
  return html;
}

// ---- experiments ---------------------------------------------------------- //
async function saveExperiment() {
  const name = ($("exp-name").value || Store.get().name || "experiment").trim();
  await API.save(name, Store.get(), active?.params || {}, Store.get().notes || "");
  ctx.setStatus(`saved “${name}”`); refreshExperimentList();
}
async function refreshExperimentList() {
  const { experiments } = await API.listExperiments();
  const dd = $("exp-load"); clear(dd); dd.append(el("option", { value: "" }, ["load…"]));
  for (const e of experiments) dd.append(el("option", { value: e }, [e]));
}
async function loadExperiment(name) {
  const data = await API.load(name);
  Store.set(data.scene, "experiment"); Store.clearSelect();
  ctx.setStatus(`loaded “${name}”`);
}
function exportJSON() {
  const blob = new Blob([JSON.stringify(Store.get(), null, 2)], { type: "application/json" });
  const a = el("a", { href: URL.createObjectURL(blob), download: (Store.get().name || "scene") + ".json" });
  document.body.append(a); a.click(); a.remove();
}

boot().catch((e) => { console.error(e); $("status").textContent = "boot error: " + e.message; });
