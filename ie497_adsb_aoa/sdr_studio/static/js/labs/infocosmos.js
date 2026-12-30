// Information Cosmos (PhasorLab Flagship E) — the information collapse as physics.
// A galaxy of received bursts (25,214) gravitationally collapses into the handful of
// aircraft that actually sent them (124), then into the few statistically INDEPENDENT
// looks the geometry really affords (~13). A sector dial re-grows the independent looks
// (13→55) — the empirical finding that km-scale localization is limited by angular
// geometry, not sample count. ICC dial swings the cluster-effective looks N↔nac.
// Counts & statistics are REAL/DERIVED (survey design-effect + Kish ESS); the angular
// recovery model is CALIBRATED to the measured anchors (illustrative).
import { el, clear as domClear } from "../ui.js";
import { labHeader } from "../provenance.js";
import { createPlayground, clear as clear3, glowSprite } from "../phasorlab/scene3d.js";
import { essCluster, sectorLooks, collapseStages, RECORDINGS, CALIBRATION } from "../phasorlab/infophys.js";

const NP = 3000;                                  // rendered points (represent the full N)
const SPREAD = CALIBRATION.measuredSpreadDeg;
let PG = null, overlayEl = null, hudEl = null, ctxRef = null;
const S = { rec: "dec8", collapse: 0, icc: 0.901, sectors: 1, playing: true, dir: 1, cinematic: false };
let pts = null, raw = null, clus = null, indep = null, hue = null, labelSprite = null, cColors = null;

function hsl(h, s, l) { // → 0xRRGGBB
  const a = s * Math.min(l, 1 - l), f = (n) => { const k = (n + h * 12) % 12; return l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)); };
  return (Math.round(f(0) * 255) << 16) | (Math.round(f(8) * 255) << 8) | Math.round(f(4) * 255);
}
const rec = () => RECORDINGS[S.rec];
function Kindep() { return Math.max(1, Math.round(sectorLooks(essCluster(rec().N, rec().nac, S.icc), S.sectors, SPREAD))); }

export const infoCosmosLab = {
  id: "infocosmos", name: "Information Cosmos", icon: "✺", tag: "25,214 → 13 looks",
  flagship: true, mode: "3d", section: "PLAYGROUND", params: {},

  async panel(ctx) {
    ctxRef = ctx;
    const p = domClear(ctx.els.params);
    p.append(labHeader("Information Cosmos",
      "A galaxy of received bursts collapses into the few aircraft that sent them, and then into the handful of statistically independent looks the geometry really gives you. Add angular sectors and watch the independent looks regrow — the reason km-scale localization is a geometry limit, not a sample-count one.",
      { chips: ["real", "derived", "theory"] }));
    this._info = el("div", { class: "metric-wrap" }); p.append(this._info);
    p.append(el("div", { class: "note", style: "margin-top:10px",
      text: "Counts (25,214 bursts, 124 aircraft) and the design-effect / effective-sample-size statistics are real and standard. The angular-recovery curve (13→55 across sectors) is calibrated to the measured anchors — illustrative, not a unique law." }));
    this.mount(ctx);
  },

  mount(ctx) {
    const host = ctx.els.threeHost;
    if (PG) { try { PG.dispose(); } catch (e) {} PG = null; }
    domClear(host);
    PG = createPlayground(host, { worldR: 16, rooftop: false, city: false, sky: false });
    PG.renderer.setClearColor(0x04060c, 1);
    PG.controls.maxPolarAngle = Math.PI;        // free orbit in space
    PG.controls.target.set(0, 0, 0);
    PG.camera.position.set(0, -26, 10);
    PG.controls.update();
    this.buildStars(PG.THREE);
    this.buildField(PG.THREE);
    PG.onFrame((t) => this.tick(t));
    this.buildOverlay(host);
    this.buildHud(host);
    this.rebuildTargets();
    this.applyCollapse();
    if (typeof window !== "undefined") window.__infocosmos = {
      set: (o) => { Object.assign(S, o); this.rebuildTargets(); this.applyCollapse(); this.syncSliders(); },
      stage: (name) => { S.playing = false; S.collapse = { raw: 0, aircraft: 1, independent: 2 }[name] ?? 0; this.applyCollapse(); this.syncSliders(); this.syncPlay(); },
      state: () => ({ ...S, Kindep: Kindep() }),
    };
  },

  buildStars(T) {
    const g = PG.groups.sky; clear3(g);
    const N = 500, pos = new Float32Array(N * 3);
    for (let i = 0; i < N; i++) { const r = 60 + Math.random() * 40, a = Math.random() * 6.28, e = (Math.random() - 0.5) * 3.14; pos[i * 3] = r * Math.cos(e) * Math.cos(a); pos[i * 3 + 1] = r * Math.cos(e) * Math.sin(a); pos[i * 3 + 2] = r * Math.sin(e); }
    const sg = new T.BufferGeometry(); sg.setAttribute("position", new T.BufferAttribute(pos, 3));
    g.add(new T.Points(sg, new T.PointsMaterial({ color: 0x6f86a8, size: 0.5, transparent: true, opacity: 0.55, fog: false })));
  },

  softTex(T) {
    const c = document.createElement("canvas"); c.width = c.height = 64;
    const g = c.getContext("2d"), grd = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    grd.addColorStop(0, "rgba(255,255,255,0.95)"); grd.addColorStop(0.35, "rgba(255,255,255,0.45)");
    grd.addColorStop(0.7, "rgba(255,255,255,0.12)"); grd.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = grd; g.fillRect(0, 0, 64, 64);
    return new T.CanvasTexture(c);
  },

  buildField(T) {
    const g = PG.groups.field; clear3(g);
    const tex = this.softTex(T);
    const geo = new T.BufferGeometry();
    const pos = new Float32Array(NP * 3), col = new Float32Array(NP * 3);
    geo.setAttribute("position", new T.BufferAttribute(pos, 3));
    geo.setAttribute("color", new T.BufferAttribute(col, 3));
    pts = new T.Points(geo, new T.PointsMaterial({ size: 0.62, map: tex, vertexColors: true, transparent: true, opacity: 0.85, sizeAttenuation: true, depthWrite: false, blending: T.AdditiveBlending }));
    g.add(pts);
    // independent-look node orbs — vivid glowing spheres (count ≤ max looks)
    this._orbs = [];
    for (let i = 0; i < 64; i++) {
      const grp = new T.Group();
      const s = new T.Mesh(new T.SphereGeometry(0.2, 16, 12), new T.MeshBasicMaterial({ color: 0x3df2a6, transparent: true, opacity: 1 }));
      const halo = glowSprite(T, 0x3df2a6, 1.35); halo.material.depthTest = false;
      grp.add(s); grp.add(halo); grp.visible = false;
      this._orbs.push({ grp, s, halo }); g.add(grp);
    }
  },

  rebuildTargets() {
    const T = PG.THREE, r = rec(), nac = r.nac, K = Kindep();
    // raw: big spherical shell cloud
    raw = new Float32Array(NP * 3); clus = new Float32Array(NP * 3); indep = new Float32Array(NP * 3);
    hue = new Float32Array(NP); cColors = new Float32Array(NP * 3);
    // cluster centers (flattened galaxy disk)
    const cc = [];
    for (let c = 0; c < nac; c++) { const a = c * 2.399963, rr = 2 + 5.5 * Math.sqrt(c / nac); cc.push([rr * Math.cos(a), rr * Math.sin(a), (Math.random() - 0.5) * 1.6]); }
    // independent nodes: K nodes on a ring, grouped into `sectors` arcs
    const inode = [];
    for (let k = 0; k < K; k++) {
      const sec = Math.floor(k * S.sectors / K), base = (sec + 0.5) / S.sectors * 2 * Math.PI;
      const within = (K <= S.sectors) ? 0 : ((k % Math.ceil(K / S.sectors)) - 0.5) * 0.5;
      const ang = base + within * (1 / S.sectors);
      inode.push([3.6 * Math.cos(ang), 3.6 * Math.sin(ang), 0]);
    }
    for (let i = 0; i < NP; i++) {
      const c = i % nac, k = c % K, h = (c / nac);
      hue[i] = h; const rgb = hsl(h, 0.7, 0.6);
      cColors[i * 3] = (rgb >> 16 & 255) / 255; cColors[i * 3 + 1] = (rgb >> 8 & 255) / 255; cColors[i * 3 + 2] = (rgb & 255) / 255;
      const rr = 9 + Math.random() * 5, a = Math.random() * 6.28, e = (Math.random() - 0.5) * 2.4;
      raw[i * 3] = rr * Math.cos(e) * Math.cos(a); raw[i * 3 + 1] = rr * Math.cos(e) * Math.sin(a); raw[i * 3 + 2] = rr * Math.sin(e) * 0.5;
      const C = cc[c], I = inode[k];
      clus[i * 3] = C[0] + (Math.random() - 0.5) * 0.5; clus[i * 3 + 1] = C[1] + (Math.random() - 0.5) * 0.5; clus[i * 3 + 2] = C[2] + (Math.random() - 0.5) * 0.3;
      indep[i * 3] = I[0] + (Math.random() - 0.5) * 0.35; indep[i * 3 + 1] = I[1] + (Math.random() - 0.5) * 0.35; indep[i * 3 + 2] = I[2] + (Math.random() - 0.5) * 0.25;
    }
    this._cc = cc; this._inode = inode; this._K = K; this._nac = nac;
    this.updateInfo();
  },

  applyCollapse() {
    if (!pts) return;
    const pos = pts.geometry.attributes.position.array, col = pts.geometry.attributes.color.array;
    const c = S.collapse, f = c < 1 ? c : 1, f2 = c < 1 ? 0 : c - 1;
    for (let i = 0; i < NP; i++) {
      const j = i * 3;
      const ax = raw[j] + (clus[j] - raw[j]) * f, ay = raw[j + 1] + (clus[j + 1] - raw[j + 1]) * f, az = raw[j + 2] + (clus[j + 2] - raw[j + 2]) * f;
      pos[j] = ax + (indep[j] - ax) * f2; pos[j + 1] = ay + (indep[j + 1] - ay) * f2; pos[j + 2] = az + (indep[j + 2] - az) * f2;
      // brighten gently as it collapses (keep hue; avoid additive blow-out to white)
      const b = 0.5 + 0.28 * c / 2;
      col[j] = cColors[j] * b; col[j + 1] = cColors[j + 1] * b; col[j + 2] = cColors[j + 2] * b;
    }
    pts.geometry.attributes.position.needsUpdate = true; pts.geometry.attributes.color.needsUpdate = true;
    pts.material.size = 0.62 - 0.40 * (c / 2);
    pts.material.opacity = 0.85 - 0.72 * f2;   // fade the dense pile so the node cores dominate the independent stage
    // independent-look node orbs light up near the independent stage
    const nodes = c < 1 ? [] : this._inode;
    for (let n = 0; n < this._orbs.length; n++) {
      const o = this._orbs[n];
      if (n < nodes.length && f2 > 0.02) {
        o.grp.visible = true; o.grp.position.set(nodes[n][0], nodes[n][1], nodes[n][2]);
        o.grp.scale.setScalar(0.55 + 0.5 * f2);
        o.s.material.opacity = Math.min(1, f2 + 0.1); o.halo.material.opacity = f2 * 0.9;
      } else o.grp.visible = false;
    }
    this.setLabel();
  },

  setLabel() {
    const T = PG.THREE, c = S.collapse;
    let txt;
    if (c < 0.5) txt = rec().N.toLocaleString() + " received bursts";
    else if (c < 1.5) txt = this._nac + " aircraft (clusters)";
    else txt = this._K + " independent looks  ·  " + S.sectors + (S.sectors > 1 ? " sectors" : " sector");
    if (labelSprite) PG.groups.ui.remove(labelSprite);
    const cv = document.createElement("canvas"); cv.width = 640; cv.height = 72;
    const g = cv.getContext("2d"); g.font = "600 40px ui-sans-serif,system-ui,sans-serif";
    g.fillStyle = c < 1.5 ? "#cfe0ec" : "#8fe0c0"; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(txt, 320, 40);
    labelSprite = new T.Sprite(new T.SpriteMaterial({ map: new T.CanvasTexture(cv), transparent: true, depthWrite: false, depthTest: false }));
    labelSprite.position.set(0, 0, 8.6); labelSprite.scale.set(12, 1.35, 1); PG.groups.ui.add(labelSprite);
  },

  tick(t) {
    if (!PG) return;
    if (S.playing) {
      S.collapse += S.dir * 0.006;
      if (S.collapse >= 2) { S.collapse = 2; S.dir = -1; } else if (S.collapse <= 0) { S.collapse = 0; S.dir = 1; }
      this.applyCollapse(); this.syncSliders();
    }
    PG.groups.field.rotation.z = t * 0.03;
  },

  updateInfo() {
    if (!this._info) return; const r = rec();
    const essC = essCluster(r.N, r.nac, S.icc), K = Kindep();
    const m = domClear(this._info);
    const row = (k, v, cls) => el("div", { class: "kv" }, [el("span", { class: "k", text: k, style: "margin-right:8px" }), el("span", { class: "v" + (cls ? " " + cls : ""), text: v })]);
    m.append(row("raw bursts", r.N.toLocaleString()));
    m.append(row("aircraft", String(r.nac)));
    m.append(row("cluster-eff. looks", essC.toFixed(0) + "  (ICC " + S.icc.toFixed(2) + ")"));
    m.append(row("independent looks", String(K) + "  (" + S.sectors + (S.sectors > 1 ? " sectors" : " sector") + ")", K > 20 ? "" : "warn"));
    this.drawFunnel();
  },

  // ---- funnel HUD ---------------------------------------------------------- //
  buildHud(host) {
    hudEl && hudEl.remove();
    const wrap = el("div", { class: "si-hud", style: "width:210px" });
    wrap.append(el("div", { class: "si-hud-h", text: "the information funnel" }));
    this._funCv = el("canvas", { width: 186, height: 170, class: "si-hud-cv", style: "width:186px;height:170px" }); wrap.append(this._funCv);
    this._funNote = el("div", { class: "si-hud-note", text: "25,214 bursts → ~13 independent looks. Angular diversity is the lever." });
    wrap.append(this._funNote);
    host.append(wrap); hudEl = wrap;
  },

  drawFunnel() {
    if (!this._funCv) return;
    const r = rec(), stages = collapseStages(r);
    const K = Kindep(); stages[stages.length - 1] = { label: "independent looks", count: K };
    const g = this._funCv.getContext("2d"); g.clearRect(0, 0, 186, 170);
    const maxL = Math.log10(stages[0].count), y0 = 14, dh = 36;
    const cols = ["#5aa9ff", "#7fe9d6", "#ffd166", "#8fe0c0"];
    stages.forEach((st, i) => {
      const w = 170 * Math.log10(Math.max(st.count, 1)) / maxL, y = y0 + i * dh;
      g.fillStyle = cols[i] + "cc"; g.fillRect(8, y, Math.max(6, w), 20);
      g.fillStyle = "#07101a"; g.font = "600 11px ui-sans-serif,system-ui"; g.textAlign = "left";
      g.fillText(st.count.toLocaleString(), 12, y + 14);
      g.fillStyle = "#9fb6cc"; g.font = "9.5px ui-sans-serif,system-ui"; g.fillText(st.label, 10, y + 32);
    });
  },

  // ---- overlay ------------------------------------------------------------- //
  buildOverlay(host) {
    overlayEl && overlayEl.remove();
    const ov = el("div", { class: "pg-overlay" });
    ov.append(el("div", { class: "pg-chip pg-title", html: "<b>Information Cosmos</b> · scrub the collapse" }));
    ov.append(el("div", { class: "pg-chip pg-metrics", html: "25,214 bursts → the few looks geometry gives" }));
    const bar = el("div", { class: "pg-bar" });
    this._sliders = {};
    const mk = (key, label, min, max, step, fmt, onchg) => {
      const wrap = el("label", { class: "si-sl" }), val = el("span", { class: "si-sl-v", text: fmt(S[key]) });
      const inp = el("input", { type: "range", min, max, step, value: S[key], class: "si-range" });
      inp.addEventListener("input", () => { S[key] = +inp.value; val.textContent = fmt(S[key]); onchg(); });
      wrap.append(el("span", { class: "si-sl-l", text: label }), inp, val);
      this._sliders[key] = { inp, val, fmt }; return wrap;
    };
    bar.append(
      mk("collapse", "collapse", 0, 2, 0.01, v => v < 1 ? "raw→clusters" : "clusters→looks", () => { S.playing = false; this.applyCollapse(); this.syncPlay(); }),
      mk("icc", "ICC", 0, 1, 0.01, v => v.toFixed(2), () => { this.rebuildTargets(); this.applyCollapse(); }),
      mk("sectors", "sectors", 1, 8, 1, v => v + "×", () => { this.rebuildTargets(); this.applyCollapse(); }),
    );
    const recSel = el("select", { class: "pg-sel" }, [["dec8", "Dec-8"], ["dec14", "Dec-14"]].map(([v, t]) => el("option", { value: v, text: t })));
    recSel.value = S.rec; recSel.addEventListener("change", () => { S.rec = recSel.value; S.icc = rec().icc; this.rebuildTargets(); this.applyCollapse(); this.syncSliders(); });
    const play = el("button", { class: "pg-btn", text: S.playing ? "⏸" : "▶" }); this._playBtn = play;
    play.addEventListener("click", () => { S.playing = !S.playing; this.syncPlay(); });
    bar.append(recSel, play);
    for (const [n, lbl] of [["raw", "bursts"], ["aircraft", "aircraft"], ["independent", "looks"]]) {
      const b = el("button", { class: "pg-btn", text: lbl }); b.addEventListener("click", () => window.__infocosmos.stage(n)); bar.append(b);
    }
    const cine = el("button", { class: "pg-btn pg-cine", text: "⛶ cinematic" });
    cine.addEventListener("click", () => this.toggleCinematic());
    ov.append(bar, cine); host.append(ov); overlayEl = ov;
  },

  syncSliders() { if (this._sliders) for (const [k, o] of Object.entries(this._sliders)) { o.inp.value = S[k]; o.val.textContent = o.fmt(S[k]); } },
  syncPlay() { if (this._playBtn) this._playBtn.textContent = S.playing ? "⏸" : "▶"; },

  toggleCinematic() {
    S.cinematic = !S.cinematic;
    const viz = document.getElementById("viz"), panel = document.getElementById("panel");
    if (viz) viz.classList.toggle("fs", S.cinematic); if (panel) panel.style.display = S.cinematic ? "none" : "";
    PG && PG.setSpin(S.cinematic);
    setTimeout(() => window.dispatchEvent(new Event("resize")), 80);
  },

  deactivate() {
    if (S.cinematic) this.toggleCinematic();
    hudEl && hudEl.remove(); hudEl = null; overlayEl && overlayEl.remove(); overlayEl = null;
    if (PG) { try { PG.dispose(); } catch (e) {} PG = null; }
  },
};
