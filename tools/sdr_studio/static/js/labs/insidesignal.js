// Inside the Signal (PhasorLab Flagship D) — fly inside the two-channel received
// burst. A horizontal IQ "scope": the two channels' complex samples as point clouds,
// their mean phasors (drag the amber channel-2 phasor to set relative phase directly),
// a floating burst-envelope ribbon, a live covariance / coherence / noise-correlation
// HUD, and a coherent-combining gauge that falls from the +3 dB ideal as the two
// channels' noise becomes correlated toward the MEASURED ρ≈0.18. Physical sliders:
// SNR, relative phase, amplitude imbalance, noise correlation, sample delay, CFO,
// phase jitter. The IQ/burst are a SYNTHETIC teaching model; the combining law is
// THEORY; ρ≈0.18/0.13, coherence 0.96/0.987 are REAL measured references.
import { el, clear as domClear } from "../ui.js";
import { labHeader } from "../provenance.js";
import { createPlayground, clear as clear3, glowSprite } from "../phasorlab/scene3d.js";
import { twoChannelIQ, covariance, coherence, eig2x2Hermitian, combiningGainDb, adsbEnvelope, REFERENCE }
  from "../phasorlab/signalphys.js";

const DEG = Math.PI / 180;
const CH1 = 0x7fe9d6, CH2 = 0xffb454;           // cyan ch1, amber ch2
const RIQ = 5.2, AMP = RIQ * 0.62;              // scope radius, unit-amplitude → world
let PG = null, overlayEl = null, hudEl = null, ctxRef = null;
const S = {
  n: 300, snrDb: 12, dPhiDeg: 40, ampDb: 0, rho: 0.18, delay: 0, cfoHz: 0, jitterDeg: 6,
  seed: 7, stage: "all", cinematic: false,
};
let meshes = {};  // persistent scene handles

function gen() {
  const x = twoChannelIQ({
    n: S.n, snrDb: S.snrDb, dPhiDeg: S.dPhiDeg, ampImbalanceDb: S.ampDb,
    noiseCorr: S.rho, sampleDelay: S.delay, cfoHz: S.cfoHz, phaseJitterDeg: S.jitterDeg,
    fs: REFERENCE.fsDefault, seed: S.seed,
  });
  const R = covariance(x.x1, x.x2);
  const coh = coherence(x.x1, x.x2);
  const eig = eig2x2Hermitian(R);
  const gain = combiningGainDb({ noiseCorr: S.rho, ampImbalanceDb: S.ampDb, snrDb: S.snrDb });
  return { x, R, coh, eig, gain };
}
const mean = (arr, k) => { let s = 0; for (const c of arr) s += c[k]; return s / arr.length; };

export const insideSignalLab = {
  id: "insidesignal", name: "Inside the Signal", icon: "◉", tag: "burst → IQ → combine",
  flagship: true, mode: "3d", section: "PLAYGROUND", params: {},

  async panel(ctx) {
    ctxRef = ctx;
    const p = domClear(ctx.els.params);
    p.append(labHeader("Inside the Signal",
      "Fly inside the two-channel burst. The scope shows each channel's complex samples and mean phasor — drag the amber channel-2 phasor to set the relative phase. Crank the inter-channel noise correlation toward the measured ρ≈0.18 and watch coherent combining fall below its +3 dB ideal. Synthetic IQ, measured ρ as reference.",
      { chips: ["synthetic", "theory", "real"] }));
    this._info = el("div", { class: "metric-wrap" }); p.append(this._info);
    p.append(el("div", { class: "note", style: "margin-top:10px",
      text: "The IQ samples are a synthetic teaching model of a received burst. The combining law is exact theory. ρ≈0.184 (Dec-8) / 0.134 (Dec-14) and coherence ≈0.96 are real measured values shown as the reference the model is set against." }));
    this.mount(ctx);
  },

  mount(ctx) {
    const host = ctx.els.threeHost;
    if (PG) { try { PG.dispose(); } catch (e) {} PG = null; }
    domClear(host);
    PG = createPlayground(host, { worldR: 13, rooftop: false, city: false, sky: true });
    PG.controls.maxPolarAngle = Math.PI * 0.86;
    PG.controls.target.set(0.8, 0, 2.4);
    PG.camera.position.set(1, -19.5, 11);
    PG.controls.update();
    const T = PG.THREE;
    meshes = {};
    this.buildScope(T);
    this.buildBurst(T);
    this.buildGauge(T);
    // persistent draggable tip for channel-2 phasor (direct manipulation of relative phase)
    const tip = new T.Mesh(new T.SphereGeometry(0.26, 16, 12),
      new T.MeshStandardMaterial({ color: CH2, emissive: CH2, emissiveIntensity: 0.95 }));
    const tipHalo = glowSprite(T, CH2, 1.25); tipHalo.material.depthTest = false; tip.add(tipHalo);
    tip.userData.draggableRoot = true; tip.userData.id = "ch2tip";
    PG.groups.ui.add(tip); meshes.tip = tip;
    PG.setDraggables([tip]);
    PG.onDrag((id, pos) => {
      if (id !== "ch2tip") return;
      S.dPhiDeg = ((Math.atan2(pos[1], pos[0]) / DEG) % 360 + 360) % 360;
      if (S.dPhiDeg > 180) S.dPhiDeg -= 360;
      this.recompute(); this.syncSliders();
    });
    PG.onFrame((t) => this.tick(t));
    this.buildOverlay(host);
    this.buildHud(host);
    this.recompute();
    if (typeof window !== "undefined") window.__insidesignal = {
      set: (o) => { Object.assign(S, o); this.recompute(); this.syncSliders(); },
      stage: (name) => this.goStage(name),
      snapMeasured: () => { S.rho = REFERENCE.noiseCorrMag.recordingA; this.recompute(); this.syncSliders(); },
      state: () => ({ ...S }),
    };
  },

  // ---- scope: IQ plane, grid, sample clouds, mean phasors ------------------ //
  buildScope(T) {
    const g = PG.groups.field; clear3(g);
    // scope disk + rings + I/Q crosshair (horizontal, z≈0)
    const disk = new T.Mesh(new T.CircleGeometry(RIQ * 1.04, 64),
      new T.MeshBasicMaterial({ color: 0x0a1622, transparent: true, opacity: 0.55 }));
    disk.position.z = 0.02; g.add(disk);
    for (const f of [1 / 3, 2 / 3, 1]) {
      const seg = 96, pts = [];
      for (let i = 0; i <= seg; i++) { const a = i / seg * Math.PI * 2; pts.push(new T.Vector3(RIQ * f * Math.cos(a), RIQ * f * Math.sin(a), 0.05)); }
      g.add(new T.Line(new T.BufferGeometry().setFromPoints(pts),
        new T.LineBasicMaterial({ color: 0x244a63, transparent: true, opacity: f === 1 ? 0.8 : 0.4 })));
    }
    for (const [dx, dy] of [[1, 0], [0, 1]]) g.add(new T.Line(
      new T.BufferGeometry().setFromPoints([new T.Vector3(-RIQ * dx, -RIQ * dy, 0.05), new T.Vector3(RIQ * dx, RIQ * dy, 0.05)]),
      new T.LineBasicMaterial({ color: 0x2b526b, transparent: true, opacity: 0.6 })));
    meshes.axisLabels = this.makeLabel(T, "I", RIQ + 0.7, 0, 0.1, CH1 === 0 ? 0xbcd : 0x8fb6cc);
    g.add(this.makeLabel(T, "I  (in-phase)", RIQ + 1.6, 0, 0.1, 0x9fc2d8));
    g.add(this.makeLabel(T, "Q", 0, RIQ + 1.0, 0.1, 0x9fc2d8));
    // two sample-cloud point sets (filled on recompute)
    for (const [key, col] of [["c1", CH1], ["c2", CH2]]) {
      const geo = new T.BufferGeometry();
      geo.setAttribute("position", new T.BufferAttribute(new Float32Array(S.n * 3), 3));
      const m = new T.Points(geo, new T.PointsMaterial({ color: col, size: 0.17, transparent: true, opacity: 0.72, sizeAttenuation: true, depthWrite: false }));
      g.add(m); meshes[key] = m;
    }
    // mean phasor arrows
    meshes.a1 = new T.ArrowHelper(new T.Vector3(1, 0, 0), new T.Vector3(0, 0, 0.12), 1, CH1, 0.5, 0.32);
    meshes.a2 = new T.ArrowHelper(new T.Vector3(1, 0, 0), new T.Vector3(0, 0, 0.14), 1, CH2, 0.5, 0.32);
    g.add(meshes.a1); g.add(meshes.a2);
  },

  buildBurst(T) {
    const g = PG.groups.fx; clear3(g);
    const env = adsbEnvelope(200, { fs: REFERENCE.fsDefault });
    const W = 12, Hh = 2.4, Zc = 5.2, y0 = 2.2, base = Zc - Hh / 2;    // vertical scope-trace panel in x-z, facing camera
    const panel = new T.Mesh(new T.PlaneGeometry(W + 1.3, Hh + 1.5),
      new T.MeshBasicMaterial({ color: 0x0a1826, transparent: true, opacity: 0.5, side: T.DoubleSide }));
    panel.rotation.x = Math.PI / 2; panel.position.set(0, y0, Zc); g.add(panel);
    // baseline, filled PPM pulses, bright envelope line
    const linePts = [], seg = [];
    for (let i = 0; i < env.length; i++) {
      const x = -W / 2 + W * i / (env.length - 1), z = base + env[i] * Hh;
      linePts.push(new T.Vector3(x, y0 - 0.03, z));
      if (env[i] > 0.5) seg.push(x, y0 - 0.03, base, x, y0 - 0.03, z);
    }
    g.add(new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(-W / 2, y0 - 0.03, base), new T.Vector3(W / 2, y0 - 0.03, base)]),
      new T.LineBasicMaterial({ color: 0x2b526b })));
    g.add(new T.LineSegments(new T.BufferGeometry().setAttribute("position", new T.Float32BufferAttribute(seg, 3)),
      new T.LineBasicMaterial({ color: 0x4fd3c0, transparent: true, opacity: 0.55 })));
    g.add(new T.Line(new T.BufferGeometry().setFromPoints(linePts), new T.LineBasicMaterial({ color: 0x9fd8ff })));
    g.add(this.makeLabel(T, "received burst · synthetic PPM", 0, y0, Zc + Hh / 2 + 0.95, 0x8fd0e6, 0.82));
    meshes.burstCursor = new T.Mesh(new T.SphereGeometry(0.14, 10, 8), new T.MeshBasicMaterial({ color: 0xffe08a }));
    meshes.burstCursor.position.set(-W / 2, y0 - 0.05, base); g.add(meshes.burstCursor);
    meshes._burst = { W, base, Hh, y0, env };
    // a faint "beam" from the burst down into the scope (signal flowing into IQ)
    g.add(new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(0, y0, base), new T.Vector3(0, 0, 0.3)]),
      new T.LineBasicMaterial({ color: 0x2f5f7a, transparent: true, opacity: 0.35 })));
  },

  buildGauge(T) {
    const g = PG.groups.cones; clear3(g);
    const X = 6.6, H = 6.2, maxDb = 3.5;
    g.add(new T.Mesh(new T.BoxGeometry(0.9, 0.9, H, 1, 1, 1),
      new T.MeshStandardMaterial({ color: 0x0c1826, transparent: true, opacity: 0.4 })).translateX(X).translateZ(H / 2));
    // ideal +3.01 dB tick ring
    const idealZ = (REFERENCE ? 3.0103 : 3) / maxDb * H;
    const tick = new T.Mesh(new T.TorusGeometry(0.75, 0.04, 8, 24), new T.MeshBasicMaterial({ color: 0x5fd38a }));
    tick.position.set(X, 0, idealZ); tick.rotation.x = Math.PI / 2; g.add(tick);
    g.add(this.makeLabel(T, "+3.01 dB ideal", X + 1.9, 0, idealZ, 0x8fe0ad, 0.72));
    g.add(this.makeLabel(T, "combining gain", X, 0, H + 0.9, 0xcfe0ec, 0.8));
    meshes.gaugeBar = new T.Mesh(new T.CylinderGeometry(0.46, 0.46, 1, 20),
      new T.MeshStandardMaterial({ color: 0x5fd38a, emissive: 0x5fd38a, emissiveIntensity: 1.1 }));
    meshes.gaugeBar.rotation.x = Math.PI / 2; g.add(meshes.gaugeBar);
    meshes.gaugeGlow = glowSprite(T, 0x5fd38a, 2.4); meshes.gaugeGlow.material.depthTest = false; g.add(meshes.gaugeGlow);
    meshes._gauge = { X, H, maxDb };
  },

  makeLabel(T, text, x, y, z, color = 0xcfe0ec, scale = 1) {
    const c = document.createElement("canvas"); c.width = 256; c.height = 64;
    const g = c.getContext("2d"); g.font = "600 30px ui-sans-serif,system-ui,sans-serif";
    g.fillStyle = "#" + color.toString(16).padStart(6, "0"); g.textAlign = "center"; g.textBaseline = "middle";
    g.fillText(text, 128, 34);
    const sp = new T.Sprite(new T.SpriteMaterial({ map: new T.CanvasTexture(c), transparent: true, depthWrite: false, depthTest: false }));
    sp.position.set(x, y, z); sp.scale.set(3.4 * scale, 0.85 * scale, 1); return sp;
  },

  // ---- recompute everything from state ------------------------------------ //
  recompute() {
    if (!PG) return;
    const T = PG.THREE, r = gen();
    this._last = r;
    // clouds
    for (const [key, arr] of [["c1", r.x.x1], ["c2", r.x.x2]]) {
      const pos = meshes[key].geometry.attributes.position.array;
      for (let i = 0; i < arr.length; i++) { pos[i * 3] = arr[i].re * AMP; pos[i * 3 + 1] = arr[i].im * AMP; pos[i * 3 + 2] = (key === "c1" ? 0.22 : 0.3); }
      meshes[key].geometry.attributes.position.needsUpdate = true;
      meshes[key].geometry.setDrawRange(0, arr.length);
    }
    // mean phasors
    const setArrow = (arrow, re, im, z) => {
      const len = Math.hypot(re, im) * AMP || 1e-3;
      arrow.position.set(0, 0, z);
      arrow.setDirection(new T.Vector3(re, im, 0).normalize());
      arrow.setLength(len, Math.min(0.6, len * 0.28), Math.min(0.4, len * 0.2));
    };
    const m1re = mean(r.x.x1, "re"), m1im = mean(r.x.x1, "im"), m2re = mean(r.x.x2, "re"), m2im = mean(r.x.x2, "im");
    setArrow(meshes.a1, m1re, m1im, 0.12); setArrow(meshes.a2, m2re, m2im, 0.14);
    meshes.tip.position.set(m2re * AMP, m2im * AMP, 0.34);
    // gauge
    const { X, H, maxDb } = meshes._gauge, gz = Math.max(0.02, Math.min(1, r.gain / maxDb)) * H;
    meshes.gaugeBar.scale.set(1, gz, 1); meshes.gaugeBar.position.set(X, 0, gz / 2);
    const good = r.gain > 2.4, col = good ? 0x5fd38a : (r.gain > 1.2 ? 0xffd166 : 0xef6f9f);
    meshes.gaugeBar.material.color.setHex(col); meshes.gaugeBar.material.emissive.setHex(col); meshes.gaugeBar.material.emissiveIntensity = 1.0;
    if (meshes.gaugeGlow) { meshes.gaugeGlow.position.set(X, 0, gz); meshes.gaugeGlow.material.color.setHex(col); }
    this.updateInfo(r); this.drawHud(r);
  },

  tick(t) {
    if (!PG) return;
    const b = meshes._burst;
    if (b && meshes.burstCursor) { const ph = (t * 0.25) % 1; meshes.burstCursor.position.x = -b.W / 2 + b.W * ph; meshes.burstCursor.position.z = b.base + b.env[Math.floor(ph * (b.env.length - 1))] * b.Hh; }
    if (meshes.gaugeBar) meshes.gaugeBar.material.emissiveIntensity = 0.4 + 0.25 * (0.5 + 0.5 * Math.sin(t * 2));
  },

  // ---- sidebar info -------------------------------------------------------- //
  updateInfo(r) {
    r = r || this._last; if (!this._info || !r) return;
    const m = domClear(this._info);
    const row = (k, v, cls) => el("div", { class: "kv" }, [el("span", { class: "k", text: k, style: "margin-right:8px" }), el("span", { class: "v" + (cls ? " " + cls : ""), text: v })]);
    m.append(row("combining gain", r.gain.toFixed(2) + " dB  (ideal +3.01)", r.gain > 2.4 ? "" : "warn"));
    m.append(row("inter-channel ρ", S.rho.toFixed(3) + (Math.abs(S.rho - REFERENCE.noiseCorrMag.recordingA) < 0.005 ? "  ← measured" : "")));
    m.append(row("coherence |γ|", r.coh.toFixed(3)));
    m.append(row("eigenvalues", "λ₁ " + r.eig.lambda1.toFixed(2) + "  ·  λ₂ " + r.eig.lambda2.toFixed(3)));
    m.append(row("relative phase Δφ", S.dPhiDeg.toFixed(0) + "°"));
    m.append(row("amp imbalance", S.ampDb.toFixed(1) + " dB"));
  },

  // ---- HUD insets: covariance ellipse + noise-correlation scatter --------- //
  buildHud(host) {
    hudEl && hudEl.remove();
    const wrap = el("div", { class: "si-hud" });
    wrap.append(el("div", { class: "si-hud-h", text: "channel covariance R" }));
    this._covCv = el("canvas", { width: 150, height: 150, class: "si-hud-cv" }); wrap.append(this._covCv);
    wrap.append(el("div", { class: "si-hud-h", text: "noise correlation  n₁ vs n₂" }));
    this._noiseCv = el("canvas", { width: 150, height: 150, class: "si-hud-cv" }); wrap.append(this._noiseCv);
    this._hudNote = el("div", { class: "si-hud-note", text: "" }); wrap.append(this._hudNote);
    host.append(wrap); hudEl = wrap;
  },

  drawHud(r) {
    if (!this._covCv) return;
    // covariance ellipse (eigenbasis of R): big axis = coherent/signal direction
    let g = this._covCv.getContext("2d"); g.clearRect(0, 0, 150, 150);
    g.strokeStyle = "#1a2c3c"; g.strokeRect(6, 6, 138, 138);
    // axis-aligned ellipse: semi-axes √λ1 (horizontal) and √λ2 (vertical). A near-flat
    // ellipse (λ2≪λ1) means the 2-channel covariance is near rank-1 → coherent/combinable.
    const cx = 75, cy = 75, sc = 52 / Math.sqrt(Math.max(r.eig.lambda1, 1e-6));
    g.strokeStyle = "#2b526b"; g.beginPath(); g.moveTo(cx, 12); g.lineTo(cx, 138); g.moveTo(12, cy); g.lineTo(138, cy); g.stroke();
    g.strokeStyle = "#7fe9d6"; g.lineWidth = 2; g.beginPath();
    g.ellipse(cx, cy, Math.sqrt(r.eig.lambda1) * sc, Math.sqrt(Math.max(r.eig.lambda2, 1e-6)) * sc, 0, 0, 7); g.stroke();
    g.fillStyle = "#8fb6cc"; g.font = "11px ui-sans-serif,system-ui"; g.fillText("λ₂/λ₁ = " + (r.eig.lambda2 / r.eig.lambda1).toFixed(3), 10, 143);
    // noise-correlation scatter: Re(n1) vs Re(n2), n = x − channel mean
    g = this._noiseCv.getContext("2d"); g.clearRect(0, 0, 150, 150);
    g.strokeStyle = "#1a2c3c"; g.strokeRect(6, 6, 138, 138);
    g.strokeStyle = "#22384a"; g.beginPath(); g.moveTo(75, 10); g.lineTo(75, 140); g.moveTo(10, 75); g.lineTo(140, 75); g.stroke();
    const x1 = r.x.x1, x2 = r.x.x2, m1 = mean(x1, "re"), m2 = mean(x2, "re");
    let sd = 0; for (let i = 0; i < x1.length; i++) sd = Math.max(sd, Math.abs(x1[i].re - m1), Math.abs(x2[i].re - m2));
    const s = 60 / (sd || 1);
    g.fillStyle = "rgba(255,180,84,0.6)";
    for (let i = 0; i < x1.length; i++) { const px = 75 + (x1[i].re - m1) * s, py = 75 - (x2[i].re - m2) * s; g.fillRect(px, py, 1.6, 1.6); }
    g.fillStyle = "#8fb6cc"; g.font = "11px ui-sans-serif,system-ui"; g.fillText("ρ = " + S.rho.toFixed(2), 10, 142);
    this._hudNote.textContent = S.rho < 0.05 ? "round blob → independent noise → full +3 dB"
      : (S.rho > 0.85 ? "collapses to a line → shared noise → no combining gain"
        : "tilted cloud → partly shared noise caps the gain");
  },

  // ---- camera stages ------------------------------------------------------- //
  goStage(name) {
    S.stage = name; if (!PG) return;
    const to = { all: [1, -19.5, 11, 0.8, 0, 2.4], scope: [0, -9.5, 6, 0, 0, 0.3], gauge: [6.6, -8, 5, 6.6, 0, 2.8], burst: [0, -8.5, 7.5, 0, 0, 5] }[name] || null;
    if (!to) return;
    const from = PG.camera.position.clone(), tgt0 = PG.controls.target.clone();
    const start = performance.now();
    const step = () => {
      const k = Math.min(1, (performance.now() - start) / 850), e = 1 - Math.pow(1 - k, 3);
      PG.camera.position.lerpVectors(from, new PG.THREE.Vector3(to[0], to[1], to[2]), e);
      PG.controls.target.lerpVectors(tgt0, new PG.THREE.Vector3(to[3], to[4], to[5]), e); PG.controls.update();
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  },

  // ---- overlay controls ---------------------------------------------------- //
  buildOverlay(host) {
    overlayEl && overlayEl.remove();
    const ov = el("div", { class: "pg-overlay" });
    ov.append(el("div", { class: "pg-chip pg-title", html: "<b>Inside the Signal</b> · drag the amber phasor" }));
    const bar = el("div", { class: "pg-bar" });
    this._sliders = {};
    const mk = (key, label, min, max, step, fmt) => {
      const wrap = el("label", { class: "si-sl" });
      const val = el("span", { class: "si-sl-v", text: fmt(S[key]) });
      const inp = el("input", { type: "range", min, max, step, value: S[key], class: "si-range" });
      inp.addEventListener("input", () => { S[key] = +inp.value; val.textContent = fmt(S[key]); this.recompute(); });
      wrap.append(el("span", { class: "si-sl-l", text: label }), inp, val);
      this._sliders[key] = { inp, val, fmt }; return wrap;
    };
    bar.append(
      mk("snrDb", "SNR", -5, 25, 1, v => v + " dB"),
      mk("dPhiDeg", "Δφ", -180, 180, 1, v => v.toFixed(0) + "°"),
      mk("ampDb", "imbalance", -18, 18, 0.5, v => v.toFixed(1) + " dB"),
      mk("rho", "noise ρ", 0, 1, 0.01, v => v.toFixed(2)),
      mk("cfoHz", "CFO", -4000, 4000, 100, v => (v / 1000).toFixed(1) + " kHz"),
      mk("jitterDeg", "jitter", 0, 30, 1, v => v + "°"),
    );
    bar.append(el("span", { class: "si-div" }));
    const snap = el("button", { class: "pg-btn", text: "snap ρ → measured 0.18" });
    snap.addEventListener("click", () => { S.rho = REFERENCE.noiseCorrMag.recordingA; this.recompute(); this.syncSliders(); });
    for (const [n, lbl] of [["all", "overview"], ["scope", "IQ scope"], ["burst", "burst"], ["gauge", "gain"]]) {
      const btn = el("button", { class: "pg-btn", text: lbl }); btn.addEventListener("click", () => this.goStage(n)); bar.append(btn);
    }
    bar.append(snap);
    const cine = el("button", { class: "pg-btn pg-cine", text: "⛶ cinematic" });
    cine.addEventListener("click", () => this.toggleCinematic());
    ov.append(el("div", { class: "pg-chip pg-metrics", html: "▶ synthetic burst · drag phasor / move sliders" }), bar, cine);
    host.append(ov); overlayEl = ov;
  },

  syncSliders() {
    if (!this._sliders) return;
    for (const [k, o] of Object.entries(this._sliders)) { o.inp.value = S[k]; o.val.textContent = o.fmt(S[k]); }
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
    hudEl && hudEl.remove(); hudEl = null; overlayEl && overlayEl.remove(); overlayEl = null;
    if (PG) { try { PG.dispose(); } catch (e) {} PG = null; }
  },
};
