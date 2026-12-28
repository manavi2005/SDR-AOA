// Invisible Sky (PhasorLab Flagship A) — an immersive 3D airspace around the
// receiver. Real recorded aircraft move along their tracks; select one, watch its
// (illustrative) signal race to the rooftop array, then dive from the km-scale sky
// down to the microsecond received burst. Smooth scale transitions tie aircraft
// motion to the RF measurement. Recorded playback — NOT live reception.
import { el, clear as domClear } from "../ui.js";
import { labHeader, provChip } from "../provenance.js";
import { createPlayground, clear as clear3, makeAntenna, glowSprite } from "../phasorlab/scene3d.js";

const DEG = Math.PI / 180;
const TYPE_COL = { "Heavy jet": 0xef6f9f, "Large jet": 0x5aa9ff, "Small jet": 0x7fe9d6, "Light": 0x5fd38a, "Rotary": 0xf2b45b, "High-perf": 0xb07bff, "Unknown": 0x90a4b8 };
let PG = null, DATA = {}, overlayEl = null, burstEl = null;
const S = { rec: "dec8", cursor: 0, playing: true, speed: 30, sel: null, follow: false, cinematic: false, phase: "sky" };
let SCALE = 0.32, worldR = 40, ALT_EXAG = 7, acMeshes = {}, trailMeshes = {}, lastT = 0;

async function load(rec) {
  if (DATA[rec]) return DATA[rec];
  const d = await (await fetch("data/" + rec + ".json")).json();
  d._ac = (d.aircraft || []).filter(a => (a.track || []).length >= 2);
  DATA[rec] = d; return d;
}
function atTime(track, t) {
  if (t <= track[0].t) return track[0];
  for (let i = 1; i < track.length; i++) if (track[i].t >= t) {
    const a = track[i - 1], b = track[i], f = (t - a.t) / Math.max(1e-6, b.t - a.t);
    return { az: a.az + (b.az - a.az) * f, el: a.el + (b.el - a.el) * f, grng: (a.grng ?? a.rng) + ((b.grng ?? b.rng) - (a.grng ?? a.rng)) * f, alt: a.alt + (b.alt - a.alt) * f };
  }
  return track[track.length - 1];
}
// aircraft ENU scene position (units): east/north from az+grng(km), up from grng*tan(el)
function scenePos(p) {
  const g = (p.grng ?? p.rng) * SCALE, dzKm = (p.grng ?? p.rng) * Math.tan((p.el || 0) * DEG);
  return [g * Math.sin(p.az * DEG), g * Math.cos(p.az * DEG), Math.max(0.4, dzKm * SCALE * ALT_EXAG)];  // altitude exaggerated ×ALT_EXAG for visibility (real el ~1°)
}

export const invSkyLab = {
  id: "invsky", name: "Invisible Sky", icon: "✦", tag: "airspace → burst",
  flagship: true, mode: "3d", section: "PLAYGROUND", params: {},

  async panel(ctx) {
    const d = await load(S.rec);
    const p = domClear(ctx.els.params);
    p.append(labHeader("Invisible Sky",
      "The airspace as the receiver sees it. Real recorded aircraft drift along their tracks; pick one and its signal races to the rooftop array, then dive from the sky down into the microsecond burst. Recorded playback — not live reception.",
      { chips: ["real", "derived", "illustrative"] }));
    this._info = el("div", { class: "metric-wrap" }); p.append(this._info);
    p.append(el("div", { class: "note", style: "margin-top:10px", text: "Altitude is exaggerated ×" + ALT_EXAG + " for visibility — real aircraft sit near the horizon (elevation ~1°). Azimuth, range and the measured phase are to scale." }));
    this.mount(ctx, d);
  },

  mount(ctx, d) {
    const host = ctx.els.threeHost;
    if (PG) { try { PG.dispose(); } catch (e) {} PG = null; }
    domClear(host);
    PG = createPlayground(host, { worldR, rooftop: false });
    this.buildGround();
    this.buildReceiver();
    acMeshes = {}; trailMeshes = {};
    this.buildAircraft(d);
    PG.onSelect((id) => { /* aircraft picking handled via marker userData below */ });
    PG.onFrame((t) => this.tick(t, d));
    this.buildOverlay(host, d);
    // low, immersive angle: look across the airspace so aircraft float above the grid
    PG.camera.position.set(worldR * 0.15, -worldR * 1.2, worldR * 0.42);
    PG.controls.target.set(0, worldR * 0.1, worldR * 0.12); PG.controls.update();
    // automation hook (for scripted verification/recording of the select→dive flow)
    if (typeof window !== "undefined") window.__invsky = {
      select: (id) => { S.sel = id; this.updateInfo(); this.drawSignal(); },
      dive: () => this.diveToBurst(),
      list: () => Object.keys(acMeshes).filter((k) => acMeshes[k].visible),
      pause: () => { S.playing = false; this.syncPlay(); },
    };
  },

  buildGround() {
    const T = PG.THREE;
    const grid = new T.GridHelper(worldR * 2, 40, 0x1c3347, 0x122030); grid.rotation.x = Math.PI / 2; grid.position.z = 0; PG.groups.static.add(grid);
    // range rings at 20/40/60/80 km
    for (const km of [20, 40, 60, 80]) {
      const r = km * SCALE, seg = 96, pts = [];
      for (let i = 0; i <= seg; i++) { const a = i / seg * Math.PI * 2; pts.push(new T.Vector3(r * Math.cos(a), r * Math.sin(a), 0.02)); }
      PG.groups.static.add(new T.Line(new T.BufferGeometry().setFromPoints(pts), new T.LineBasicMaterial({ color: 0x24455c, transparent: true, opacity: 0.5 })));
    }
  },

  buildReceiver() {
    const T = PG.THREE;
    for (const x of [-0.5, 0.5]) { const a = makeAntenna(T, { h: 1.1, r: 0.12, color: 0x7fe9d6 }); a.position.set(x, 0, 0); PG.groups.ant.add(a); }
    const halo = glowSprite(T, 0x7fe9d6, 3); halo.position.set(0, 0, 0.6); halo.material.depthTest = false; PG.groups.ant.add(halo);
  },

  buildAircraft(d) {
    const T = PG.THREE;
    clear3(PG.groups.air);
    d._ac.forEach((a) => {
      const col = TYPE_COL[a.type] || TYPE_COL.Unknown;
      const g = new T.Group();
      const dot = new T.Mesh(new T.SphereGeometry(0.28, 12, 10), new T.MeshStandardMaterial({ color: col, emissive: col, emissiveIntensity: 1.2 }));
      g.add(dot);
      const halo = glowSprite(T, col, 1.3); halo.material.depthTest = false; g.add(halo);
      g.userData.draggableRoot = true; g.userData.id = a.icao; g.userData.ac = a;
      PG.groups.air.add(g); acMeshes[a.icao] = g;
    });
    // pooled vertical drop-lines (aircraft → ground) so altitude reads at a glance
    const dpos = new Float32Array(d._ac.length * 2 * 3);
    const dg = new T.BufferGeometry(); dg.setAttribute("position", new T.BufferAttribute(dpos, 3));
    this._dropGeo = dg; this._dropIdx = {}; d._ac.forEach((a, i) => this._dropIdx[a.icao] = i);
    PG.groups.fx.add(new T.LineSegments(dg, new T.LineBasicMaterial({ color: 0x2b5670, transparent: true, opacity: 0.35 })));
    // make aircraft pickable through the drag/select ray
    PG.setDraggables(Object.values(acMeshes));
    PG.onDrag(() => {});  // disable drag-move; we only want selection
    PG.onSelect((id) => { S.sel = id; this.updateInfo(); this.drawSignal(); });
  },

  tick(t, d) {
    if (!PG) return;
    const T = PG.THREE;
    if (S.playing) { const dt = lastT ? (t - lastT) : 0; S.cursor += dt * S.speed; if (S.cursor > d.duration_s) S.cursor = 0; }
    lastT = t;
    // move aircraft + update drop-lines
    const dp = this._dropGeo && this._dropGeo.attributes.position;
    for (const a of d._ac) {
      const m = acMeshes[a.icao]; if (!m) continue;
      const active = S.cursor >= a.track[0].t && S.cursor <= a.track[a.track.length - 1].t;
      m.visible = active;
      const bi = (this._dropIdx[a.icao] || 0) * 6;
      if (active) {
        const sp = scenePos(atTime(a.track, S.cursor)); m.position.set(sp[0], sp[1], sp[2]);
        if (dp) { dp.array[bi] = sp[0]; dp.array[bi + 1] = sp[1]; dp.array[bi + 2] = sp[2]; dp.array[bi + 3] = sp[0]; dp.array[bi + 4] = sp[1]; dp.array[bi + 5] = 0.02; }
      } else if (dp) { for (let k = 0; k < 6; k++) dp.array[bi + k] = 0; }
    }
    if (dp) dp.needsUpdate = true;
    // selected signal pulse travels inward
    if (S.sel && acMeshes[S.sel] && S.sel && PG.groups.waves) {
      clear3(PG.groups.waves);
      const m = acMeshes[S.sel]; if (m.visible) {
        const p = m.position, n = 3;
        for (let k = 0; k < n; k++) {
          const ph = (t * 0.6 + k / n) % 1;        // 0 at aircraft → 1 at receiver
          const x = p.x * (1 - ph), y = p.y * (1 - ph), z = p.z * (1 - ph);
          const s = new T.Mesh(new T.SphereGeometry(0.18 + ph * 0.5, 10, 8), new T.MeshBasicMaterial({ color: 0x9fd8ff, transparent: true, opacity: 0.5 * (1 - ph) }));
          s.position.set(x, y, z); PG.groups.waves.add(s);
        }
      }
    }
    if (S.follow && S.sel && acMeshes[S.sel] && acMeshes[S.sel].visible) {
      const p = acMeshes[S.sel].position; PG.controls.target.lerp(p, 0.04);
    }
    if (overlayEl && this._timeChip) this._timeChip.textContent = fmt(S.cursor) + " / " + fmt(d.duration_s);
  },

  drawSignal() {
    if (!PG || !S.sel) return; const T = PG.THREE;
    clear3(PG.groups.base);
    const m = acMeshes[S.sel]; if (!m || !m.visible) return;
    const g = new T.BufferGeometry().setFromPoints([m.position.clone(), new T.Vector3(0, 0, 0.5)]);
    PG.groups.base.add(new T.Line(g, new T.LineBasicMaterial({ color: 0xffd166, transparent: true, opacity: 0.7 })));
    // highlight selected
    for (const [icao, mesh] of Object.entries(acMeshes)) { const halo = mesh.children[1]; if (halo) halo.scale.setScalar(icao === S.sel ? 2.4 : 1.3); }
  },

  // ---- dive: km airspace → receiver → microsecond burst ------------------ //
  diveToBurst() {
    if (!S.sel) return;
    const d = DATA[S.rec], a = d._ac.find(x => x.icao === S.sel); if (!a) return;
    S.playing = false; this.syncPlay();
    // camera swoops to the receiver
    PG.controls.target.set(0, 0, 0.5);
    const start = performance.now(), from = PG.camera.position.clone(), to = new PG.THREE.Vector3(2.2, -3.2, 1.6);
    const step = () => {
      const k = Math.min(1, (performance.now() - start) / 1100), e = 1 - Math.pow(1 - k, 3);
      PG.camera.position.lerpVectors(from, to, e); PG.controls.update();
      if (k < 1) requestAnimationFrame(step); else this.showBurst(a);
    };
    requestAnimationFrame(step);
  },

  showBurst(a) {
    // 2D phasor overlay of this aircraft's MEASURED inter-channel phase samples
    const host = PG.renderer.domElement.parentElement;
    burstEl && burstEl.remove();
    const wrap = el("div", { class: "pg-burst" });
    wrap.append(el("div", { class: "pg-burst-h", html: `<b>${a.icao}${a.callsign ? " · " + a.callsign.trim() : ""}</b> — received burst · measured 2-channel phasor` }));
    const cv = el("canvas", { width: 320, height: 320, class: "pg-burst-cv" }); wrap.append(cv);
    wrap.append(el("div", { class: "pg-burst-note", text: "Each arm = one burst's measured inter-channel phase (RX2−RX1). High per-burst coherence, but the 12λ wrap means the direction stays ambiguous." }));
    const close = el("button", { class: "pg-btn", text: "↩ back to the sky", style: "margin-top:8px" });
    close.addEventListener("click", () => { wrap.remove(); burstEl = null; PG.fit([0, 0, 2], worldR * 1.4); });
    wrap.append(close);
    host.append(wrap); burstEl = wrap;
    // draw phasors
    const g = cv.getContext("2d"), cx = 160, cy = 160, R = 130;
    g.clearRect(0, 0, 320, 320);
    g.strokeStyle = "#24455c"; g.beginPath(); g.arc(cx, cy, R, 0, 7); g.stroke();
    g.strokeStyle = "#1a2c3c"; for (const rr of [R / 3, 2 * R / 3]) { g.beginPath(); g.arc(cx, cy, rr, 0, 7); g.stroke(); }
    const meas = (a.meas || []).slice(0, 60);
    for (const [, ph, coh] of meas) {
      const r = R * Math.max(0.2, coh || 0.6), ang = ph * DEG;
      g.strokeStyle = `rgba(127,233,214,${0.25 + 0.5 * (coh || 0.6)})`; g.lineWidth = 1.5;
      g.beginPath(); g.moveTo(cx, cy); g.lineTo(cx + r * Math.sin(ang), cy - r * Math.cos(ang)); g.stroke();
    }
    g.fillStyle = "#ffd166"; g.beginPath(); g.arc(cx, cy, 4, 0, 7); g.fill();
  },

  buildOverlay(host, d) {
    overlayEl && overlayEl.remove();
    const ov = el("div", { class: "pg-overlay" });
    ov.append(el("div", { class: "pg-chip pg-title", html: "<b>Invisible Sky</b> · click an aircraft" }));
    this._timeChip = el("span");
    ov.append(el("div", { class: "pg-chip pg-metrics" }, [el("span", { html: "▶ RECORDED · " }), this._timeChip]));
    const bar = el("div", { class: "pg-bar" });
    const recSel = el("select", { class: "pg-sel" }, [["dec8", "Dec-8"], ["dec14", "Dec-14"]].map(([v, t]) => el("option", { value: v, text: t })));
    recSel.value = S.rec; recSel.addEventListener("change", async () => { S.rec = recSel.value; S.sel = null; S.cursor = 0; this.panel(ctxRef); });
    const playBtn = el("button", { class: "pg-btn", text: S.playing ? "⏸" : "▶" });
    playBtn.addEventListener("click", () => { S.playing = !S.playing; this.syncPlay(); });
    this._playBtn = playBtn;
    const spd = el("select", { class: "pg-sel" }, [10, 30, 60, 120].map(v => el("option", { value: v, text: v + "×", ...(v === S.speed ? { selected: "" } : {}) })));
    spd.addEventListener("change", () => { S.speed = +spd.value; });
    const followBtn = el("button", { class: "pg-btn", text: "◎ follow" });
    followBtn.addEventListener("click", () => { S.follow = !S.follow; followBtn.classList.toggle("on", S.follow); });
    const dive = el("button", { class: "pg-btn", text: "⤓ dive to burst" });
    dive.addEventListener("click", () => this.diveToBurst());
    bar.append(el("span", { class: "pg-lbl", text: "capture" }), recSel, playBtn, spd, followBtn, dive);
    const cine = el("button", { class: "pg-btn pg-cine", text: "⛶ cinematic" });
    cine.addEventListener("click", () => this.toggleCinematic());
    ov.append(bar, cine);
    host.append(ov); overlayEl = ov;
  },

  syncPlay() { if (this._playBtn) this._playBtn.textContent = S.playing ? "⏸" : "▶"; },

  updateInfo() {
    if (!this._info) return; const d = DATA[S.rec]; const a = d && d._ac.find(x => x.icao === S.sel);
    const m = this._info; domClear(m);
    if (!a) { m.append(el("div", { class: "muted small", text: "Click an aircraft to inspect its signal." })); return; }
    const p = atTime(a.track, S.cursor);
    const row = (k, v) => el("div", { class: "kv" }, [el("span", { class: "k", text: k, style: "margin-right:8px" }), el("span", { class: "v", text: v })]);
    m.append(row("aircraft", a.icao + (a.callsign ? " · " + a.callsign.trim() : "")));
    m.append(row("type", a.type || "Unknown"));
    m.append(row("bearing", (p.az || 0).toFixed(0) + "° · el " + (p.el || 0).toFixed(1) + "°"));
    m.append(row("range", (p.grng ?? p.rng ?? 0).toFixed(0) + " km · " + Math.round(a.alt || p.alt || 0) + " ft"));
    m.append(row("bursts", String((a.meas || []).length)));
  },

  toggleCinematic() {
    S.cinematic = !S.cinematic;
    const viz = document.getElementById("viz"), panel = document.getElementById("panel");
    if (viz) viz.classList.toggle("fs", S.cinematic); if (panel) panel.style.display = S.cinematic ? "none" : "";
    PG && PG.setSpin(S.cinematic);
    setTimeout(() => window.dispatchEvent(new Event("resize")), 80);
  },

  deactivate() {
    if (S.cinematic) this.toggleCinematic();
    burstEl && burstEl.remove(); burstEl = null; overlayEl && overlayEl.remove(); overlayEl = null;
    if (PG) { try { PG.dispose(); } catch (e) {} PG = null; }
  },
};
let ctxRef = null;
const _origPanel = invSkyLab.panel;
invSkyLab.panel = function (ctx) { ctxRef = ctx; return _origPanel.call(this, ctx); };
function fmt(s) { s = Math.max(0, Math.round(s)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }
