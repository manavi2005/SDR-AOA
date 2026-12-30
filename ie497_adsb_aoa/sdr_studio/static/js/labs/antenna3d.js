// Antenna Builder (PhasorLab Flagship C) — an immersive 3D rooftop sandbox.
// Pick up / move / add / remove real antennas on a rooftop; the radiation-pattern
// lobe, the baselines and the ambiguity cones update live around the physical
// objects. Near-fullscreen Three.js scene with minimal floating controls.
// All configs beyond our real 2-channel ~3.3 m baseline are COUNTERFACTUAL sims.
import { el, clear as domClear } from "../ui.js";
import { labHeader, provChip, registerSelfTest, approx } from "../provenance.js";
import { createPlayground, clear as clear3, makeAntenna, glowSprite } from "../phasorlab/scene3d.js";
import { arrayFactorField, lobeMeshData, directivityEstimate, arrayfactorTests } from "../phasorlab/arrayfactor.js";
import { admissibleBranches, unitBaseline, perpBasis, coneRing3D, phaseFromC } from "../phasorlab/ambiguity.js";

const LAM = 0.2750;                 // m, 1090 MHz
// presets: antenna [x,y] in metres on the roof
const PRESETS = {
  "our 3.3 m (12λ)": [[-1.65, 0], [1.65, 0]],
  "λ/2 pair": [[-0.069, 0], [0.069, 0]],
  "perpendicular": [[0, -1.65], [0, 1.65]],
  "3-element L": [[-1.65, -1.65], [1.65, -1.65], [-1.65, 1.65]],
  "4-element square": [[-1.4, -1.4], [1.4, -1.4], [1.4, 1.4], [-1.4, 1.4]],
  "asymmetric 3": [[-2.2, -0.6], [1.1, -1.8], [1.9, 1.5]],
};
const LOBE_R = 3.6;                 // display radius of the pattern balloon (m)

let PG = null;                      // playground instance
const S = { ants: [], sel: null, showPattern: true, showCones: false, showWaves: false, compare: false, cinematic: false };
let antMeshes = [], overlayEl = null, ctxRef = null;

registerSelfTest("antenna3d", "presets have valid 2D coords", () =>
  Object.values(PRESETS).every(p => p.length >= 1 && p.every(c => c.length === 2)));
for (const [n, ok] of arrayfactorTests(approx)) registerSelfTest("antenna3d", "af:" + n, () => ok);

function antsM() { return S.ants.map(a => [a[0], a[1], 0]); }
function centroid() { const n = S.ants.length || 1; return S.ants.reduce((s, a) => [s[0] + a[0] / n, s[1] + a[1] / n], [0, 0]); }

export const antenna3dLab = {
  id: "antenna3d", name: "Antenna Builder", icon: "🛠", tag: "build an array",
  flagship: true, mode: "3d", section: "PLAYGROUND", params: {},

  panel(ctx) {
    ctxRef = ctx;
    if (!S.ants.length) S.ants = PRESETS["our 3.3 m (12λ)"].map(c => c.slice());
    // minimal research-side panel: title + provenance + live metrics
    const p = domClear(ctx.els.params);
    p.append(labHeader("Antenna Builder",
      "Grab the antennas and move them on the roof. The glowing radiation-pattern lobe, the baselines and the ambiguity cones rebuild live around them. Start from our real 3.3 m pair, then design something better — every change past the 2-channel system is a counterfactual simulation.",
      { chips: ["real", "synthetic", "theory"], testGroup: "antenna3d" }));
    this._metrics = el("div", { class: "metric-wrap" }); p.append(this._metrics);

    // build the immersive scene in threeHost
    this.mount(ctx);
    this.rebuild();
    this.updateMetrics();
  },

  mount(ctx) {
    const hostWrap = ctx.els.threeHost;   // already position:absolute;inset:0 (fills #viz; is its own containing block)
    if (PG) { try { PG.dispose(); } catch (e) {} PG = null; }
    domClear(hostWrap);
    PG = createPlayground(hostWrap, { worldR: 7 });
    PG.onDrag((id, pos) => { S.ants[id] = [pos[0], pos[1]]; this.rebuildField(); this.updateMetrics(); });
    PG.onSelect((id) => { S.sel = id; this.highlight(); });
    PG.onFrame((t) => this.animateWaves(t));
    this.buildOverlay(hostWrap);
  },

  // ---- scene geometry ---------------------------------------------------- //
  rebuild() {
    if (!PG) return;
    const T = PG.THREE;
    clear3(PG.groups.ant); antMeshes = [];
    S.ants.forEach((a, i) => {
      const col = i === S.sel ? 0xffd166 : 0x7fe9d6;
      const m = makeAntenna(T, { h: 1.9, r: 0.19, color: col });
      m.position.set(a[0], a[1], 0); m.userData.draggableRoot = true; m.userData.id = i;
      const halo = glowSprite(T, col, 1.2); halo.position.set(0, 0, 2.05); halo.material.depthTest = false; halo.renderOrder = 10; m.add(halo);   // always visible through the lobe
      const base = glowSprite(T, col, 1.4); base.position.set(0, 0, 0.12); base.material.opacity = 0.7; base.material.depthTest = false; base.renderOrder = 10; m.add(base);
      const whipMesh = m.children[1]; if (whipMesh) whipMesh.renderOrder = 9;
      PG.groups.ant.add(m); antMeshes.push(m);
    });
    PG.setDraggables(antMeshes);
    this.rebuildField();
  },

  rebuildField() {
    if (!PG) return;
    const T = PG.THREE;
    // baselines
    clear3(PG.groups.base);
    for (let i = 0; i < S.ants.length; i++) for (let j = i + 1; j < S.ants.length; j++) {
      const g = new T.BufferGeometry().setFromPoints([new T.Vector3(S.ants[i][0], S.ants[i][1], 0.1), new T.Vector3(S.ants[j][0], S.ants[j][1], 0.1)]);
      PG.groups.base.add(new T.Line(g, new T.LineBasicMaterial({ color: 0x3a5a70, transparent: true, opacity: 0.8 })));
    }
    // radiation-pattern lobe balloon
    clear3(PG.groups.field);
    if (S.showPattern && S.ants.length >= 1) {
      const field = arrayFactorField(antsM(), LAM, { nAz: 72, nEl: 24 });
      const md = lobeMeshData(field, { floorDb: -30, scale: LOBE_R });
      const geo = new T.BufferGeometry();
      geo.setAttribute("position", new T.BufferAttribute(md.positions, 3));
      geo.setAttribute("color", new T.BufferAttribute(md.colors, 3));
      geo.setIndex(new T.BufferAttribute(md.indices, 1)); geo.computeVertexNormals();
      const c = centroid();
      const mesh = new T.Mesh(geo, new T.MeshStandardMaterial({ vertexColors: true, transparent: true, opacity: 0.6, roughness: 0.35, metalness: 0.1, side: T.DoubleSide, emissive: 0x0a2230, emissiveIntensity: 0.55, depthWrite: false }));
      mesh.position.set(c[0], c[1], 0.2); PG.groups.field.add(mesh);
      // wireframe overlay for the lobe structure
      const wire = new T.Mesh(geo, new T.MeshBasicMaterial({ color: 0x9fe8ff, wireframe: true, transparent: true, opacity: 0.1, depthWrite: false }));
      wire.position.copy(mesh.position); PG.groups.field.add(wire);
    }
    // ambiguity cones for the dominant baseline (normalized indicator)
    clear3(PG.groups.cones);
    if (S.showCones && S.ants.length >= 2) this.buildCones();
    // original-vs-custom ghost
    if (S.compare) this.buildCompareGhost();
  },

  buildCones() {
    const T = PG.THREE;
    // dominant baseline = longest pair; its length sets D/λ and orientation
    let bi = 0, bj = 1, best = -1;
    for (let i = 0; i < S.ants.length; i++) for (let j = i + 1; j < S.ants.length; j++) {
      const d = Math.hypot(S.ants[i][0] - S.ants[j][0], S.ants[i][1] - S.ants[j][1]);
      if (d > best) { best = d; bi = i; bj = j; }
    }
    const Dlam = best / LAM;
    const psi = (Math.atan2(S.ants[bj][0] - S.ants[bi][0], S.ants[bj][1] - S.ants[bi][1]) / Math.PI * 180 + 360) % 180;
    const b = unitBaseline(psi, 0), [e1, e2] = perpBasis(b);
    // sample a representative measured-ish phase sweep: show every admissible cone for phi=0
    const branches = admissibleBranches(0, Dlam, 0);
    const R = PG.worldR * 0.82, c = centroid();
    branches.forEach((br) => {
      const ring = coneRing3D(br.c, b, e1, e2, R, 60, true);
      const pts = []; for (let k = 0; k < ring.x.length; k++) if (ring.x[k] != null) pts.push(new T.Vector3(c[0] + ring.x[k], c[1] + ring.y[k], ring.z[k]));
      if (pts.length < 2) return;
      const g = new T.BufferGeometry().setFromPoints(pts);
      PG.groups.cones.add(new T.Line(g, new T.LineBasicMaterial({ color: 0x4fd1c5, transparent: true, opacity: 0.16 })));
    });
  },

  buildCompareGhost() {
    const T = PG.THREE;
    const field = arrayFactorField([[-1.65, 0, 0], [1.65, 0, 0]], LAM, { nAz: 60, nEl: 20 });
    const md = lobeMeshData(field, { floorDb: -30, scale: LOBE_R });
    const geo = new T.BufferGeometry();
    geo.setAttribute("position", new T.BufferAttribute(md.positions, 3));
    geo.setIndex(new T.BufferAttribute(md.indices, 1));
    const ghost = new T.Mesh(geo, new T.MeshBasicMaterial({ color: 0xf2b45b, wireframe: true, transparent: true, opacity: 0.14 }));
    ghost.position.set(-PG.worldR * 0.9, 0, 0.05); PG.groups.field.add(ghost);
  },

  animateWaves(t) {
    if (!PG) return; const T = PG.THREE;
    if (!S.showWaves) { if (PG.groups.waves.children.length) clear3(PG.groups.waves); return; }
    clear3(PG.groups.waves);
    const c = centroid();
    for (let k = 0; k < 4; k++) {
      const phase = (t * 0.5 + k / 4) % 1;
      const r = 0.3 + phase * PG.worldR * 0.9;
      const ring = new T.Mesh(new T.RingGeometry(r, r + 0.06, 72),
        new T.MeshBasicMaterial({ color: 0x5aa9ff, transparent: true, opacity: 0.35 * (1 - phase), side: T.DoubleSide }));
      ring.position.set(c[0], c[1], 0.03); PG.groups.waves.add(ring);
    }
  },

  highlight() {
    if (!PG) return; const T = PG.THREE;
    antMeshes.forEach((m, i) => {
      const tip = m.children[2];
      if (tip && tip.material) { tip.material.color.set(i === S.sel ? 0xffd166 : 0x7fe9d6); tip.material.emissive.set(i === S.sel ? 0xffd166 : 0x7fe9d6); }
    });
    this.updateMetrics();
  },

  // ---- floating controls over the scene ---------------------------------- //
  buildOverlay(hostWrap) {
    overlayEl && overlayEl.remove();
    const ov = el("div", { class: "pg-overlay" });
    // top-left title chip
    ov.append(el("div", { class: "pg-chip pg-title", html: "<b>Antenna Builder</b> · drag an antenna" }));
    // bottom control bar
    const bar = el("div", { class: "pg-bar" });
    const presetSel = el("select", { class: "pg-sel" }, Object.keys(PRESETS).map(k => el("option", { value: k, text: k })));
    presetSel.addEventListener("change", () => { S.ants = PRESETS[presetSel.value].map(c => c.slice()); S.sel = null; this.rebuild(); this.updateMetrics(); });
    const btn = (label, on) => { const b = el("button", { class: "pg-btn", text: label }); b.addEventListener("click", on); return b; };
    const tog = (label, key) => { const b = el("button", { class: "pg-btn" + (S[key] ? " on" : ""), text: label }); b.addEventListener("click", () => { S[key] = !S[key]; b.classList.toggle("on", S[key]); this.rebuildField(); }); return b; };
    bar.append(
      el("span", { class: "pg-lbl", text: "preset" }), presetSel,
      btn("＋ antenna", () => { if (S.ants.length < 6) { const c = centroid(); S.ants.push([c[0] + 1.2, c[1] + 1.2]); this.rebuild(); this.updateMetrics(); } }),
      btn("－ antenna", () => { if (S.ants.length > 1) { S.ants.pop(); S.sel = null; this.rebuild(); this.updateMetrics(); } }),
      tog("pattern", "showPattern"), tog("cones", "showCones"), tog("waves", "showWaves"), tog("compare vs 3.3 m", "compare"),
    );
    // right: cinematic fullscreen
    const cine = el("button", { class: "pg-btn pg-cine", text: "⛶ cinematic" });
    cine.addEventListener("click", () => this.toggleCinematic());
    const live = el("div", { class: "pg-chip pg-metrics" });
    this._liveChip = live;
    ov.append(bar, cine, live);
    hostWrap.append(ov); overlayEl = ov;
  },

  toggleCinematic() {
    S.cinematic = !S.cinematic;
    const viz = document.getElementById("viz");
    const panel = document.getElementById("panel");
    if (viz) viz.classList.toggle("fs", S.cinematic);
    if (panel) panel.style.display = S.cinematic ? "none" : "";
    PG && PG.setSpin(S.cinematic);
    setTimeout(() => PG && PG.renderer && window.dispatchEvent(new Event("resize")), 80);
  },

  updateMetrics() {
    if (!this._metrics) return;
    const m = this._metrics; domClear(m);
    const field = S.ants.length >= 1 ? arrayFactorField(antsM(), LAM, { nAz: 48, nEl: 16 }) : null;
    const dir = field ? directivityEstimate(field) : 0;
    // dominant baseline
    let best = 0; for (let i = 0; i < S.ants.length; i++) for (let j = i + 1; j < S.ants.length; j++) best = Math.max(best, Math.hypot(S.ants[i][0] - S.ants[j][0], S.ants[i][1] - S.ants[j][1]));
    const Dlam = best / LAM;
    const nBranch = best > 0 ? admissibleBranches(0, Dlam, 0).length : 1;
    const row = (k, v) => el("div", { class: "kv" }, [el("span", { class: "k", text: k, style: "margin-right:8px" }), el("span", { class: "v", text: v })]);
    m.append(row("elements", String(S.ants.length)));
    m.append(row("max baseline", best.toFixed(2) + " m  (" + Dlam.toFixed(1) + "λ)"));
    m.append(row("ambiguity cones", best > 0 ? String(nBranch) : "—"));
    m.append(row("directivity", dir.toFixed(1) + " dB"));
    if (this._liveChip) this._liveChip.innerHTML = `<b>${S.ants.length}</b> el · <b>${best.toFixed(2)} m</b> (${Dlam.toFixed(1)}λ) · <b>${best > 0 ? nBranch : "—"}</b> cones · <b>${dir.toFixed(1)} dB</b>`;
  },

  deactivate() {
    if (S.cinematic) this.toggleCinematic();
    overlayEl && overlayEl.remove(); overlayEl = null;
    if (PG) { try { PG.dispose(); } catch (e) {} PG = null; }
  },
};
