// Wave Physics Playground (spec section 8) — a scientifically-grounded, fully
// interactive scalar-wave sandbox. STATIC-SAFE: no Python engine (ctx.API) is
// touched; everything is client-side first-principles math + one real datum read
// from data/metrology.json for scale.
//
// Honesty model (spec 13/14):
//   illustrative — the animated 2-D field map, the moving wavefronts, the
//                  reflector. A simplified SCALAR wave, NOT a full EM simulation
//                  (no polarization, no vector fields, no real boundary conditions).
//   theory       — the closed-form array factor, null and grating-lobe counts.
//   synthetic    — the "measured" combined output (phasor sum + injected noise).
//   real         — the single 1090 MHz instrument number shown for scale (metrology).
import { el, clear, slider, segmented, note, h, expl } from "../ui.js";
import { labHeader, provChip, provLegend, registerSelfTest, approx } from "../provenance.js";
import { loadMetrology, datum, SYS } from "../findings.js";

const D2R = Math.PI / 180;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
function randn() { let u = 0, v = 0; while (u === 0) u = Math.random(); while (v === 0) v = Math.random(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }

// ---- pure physics helpers (shared by the renderer AND the self-tests) ------ //
// Combined amplitude of two equal-ish sources with a relative phase (radians).
function twoSourceAmp(a1, a2, relPhase) {
  return Math.hypot(a1 + a2 * Math.cos(relPhase), a2 * Math.sin(relPhase));
}
// Uniform-linear-array factor: N equal elements, spacing d/λ, wave from thetaDeg
// (deg off broadside), steered to steerDeg. Returns complex sum + magnitude.
function arrayFactor(N, dLambda, thetaDeg, steerDeg = 0) {
  const psi = 2 * Math.PI * dLambda * (Math.sin(thetaDeg * D2R) - Math.sin(steerDeg * D2R));
  let re = 0, im = 0;
  for (let n = 0; n < N; n++) { re += Math.cos(n * psi); im += Math.sin(n * psi); }
  return { re, im, mag: Math.hypot(re, im) };
}
// How many ambiguous / grating directions fall in the visible region sinθ∈[-1,1]
// for a source at steerDeg with spacing d/λ: sinθ_g = sinθ0 + m/(d/λ), m≠0.
function gratingLobes(dLambda, steerDeg = 0) {
  const s0 = Math.sin(steerDeg * D2R); let c = 0;
  for (let m = -30; m <= 30; m++) { if (m === 0) continue; if (Math.abs(s0 + m / dLambda) <= 1 + 1e-9) c++; }
  return c;
}

// ---- self-tests: every simulated model has a limiting-case check (spec 14) -- //
registerSelfTest("wavephysics", "two in-phase sources at broadside → 2× amplitude",
  () => ({ pass: approx(twoSourceAmp(1, 1, 0), 2) && approx(twoSourceAmp(1, 0, 0), 1), detail: "|1∠0 + 1∠0| = 2, single = 1" }));
registerSelfTest("wavephysics", "half-wave path difference → perfect null",
  () => ({ pass: approx(twoSourceAmp(1, 1, Math.PI), 0, 1e-9), detail: "|1∠0 + 1∠π| ≈ 0" }));
registerSelfTest("wavephysics", "λ/2 spacing grating-free; λ spacing is not (broadside)",
  () => ({ pass: gratingLobes(0.5, 0) === 0 && gratingLobes(1.0, 0) >= 1, detail: `d=λ/2 → ${gratingLobes(0.5, 0)} lobes, d=λ → ${gratingLobes(1.0, 0)}` }));
registerSelfTest("wavephysics", "broadside main-lobe peak = N (any spacing)",
  () => ({ pass: approx(arrayFactor(5, 0.5, 0).mag, 5, 1e-9) && approx(arrayFactor(5, 1.3, 0).mag, 5, 1e-9), detail: "ΣnθΨ(0)=N" }));
registerSelfTest("wavephysics", "d=λ grating lobe reaches full gain at endfire",
  () => ({ pass: approx(arrayFactor(4, 1.0, 90, 0).mag, 4, 1e-9), detail: "|AF(90°)| = N = alias of broadside" }));

// ---- interactive state (persists across panel rebuilds) -------------------- //
let lambdaPx = 56;      // wavelength in field-panel pixels (teaching units)
let nElem = 4;          // receive-array elements (small array)
let dLambda = 0.5;      // element spacing in wavelengths
let thetaDeg = 20;      // source 1 direction (deg off broadside)
let theta2Deg = -30;    // source 2 direction
let nSources = 1;       // 1 or 2 sources
let coherent = true;    // coherent vs incoherent (2-source)
let relPhaseDeg = 0;    // coherent relative phase (0 = constructive, 180 = destructive)
let nearField = false;  // far field (plane wave) vs near field (spherical)
let srcDistPx = 110;    // near-field source range
let reflectorOn = false;// hypothetical reflector (illustrative)
let reflCoeff = 0.6;    // reflector strength
let noise = 0.0;        // injected noise σ (0..1)
let running = true;     // animation play/pause
let speed = 1.0;        // slow-motion multiplier
let advanced = false;   // simple vs advanced (numeric) overlays

// ---- animation scratch (NOT user params) ----------------------------------- //
const anim = { raf: 0, canvas: null, c2d: null, offc: null, off: null, cssW: 0,
  simPhase: 0, phi2: 0, last: 0, stepOnce: false, trace: [], live: null, lastRes: 0, cur: {} };

function buildCanvas(host) {
  if (anim.raf) { cancelAnimationFrame(anim.raf); anim.raf = 0; }
  const wrap = el("div", { class: "plot wide" });
  const cv = document.createElement("canvas");
  cv.style.width = "100%"; cv.style.height = "470px"; cv.style.display = "block";
  wrap.append(cv); host.append(wrap);
  anim.canvas = cv; anim.c2d = cv.getContext("2d"); anim.cssW = 0; anim.trace = []; anim.last = 0;
  if (!anim.offc) { anim.offc = document.createElement("canvas"); anim.off = anim.offc.getContext("2d"); }
  anim.raf = requestAnimationFrame(loop);
}

function loop(now) {
  const cv = anim.canvas;
  if (!cv || !cv.isConnected) { anim.raf = 0; return; }   // self-stop; update() rebuilds
  const dt = Math.min(0.05, (now - (anim.last || now)) / 1000); anim.last = now;
  let advancing = false;
  if (running) { anim.simPhase += dt * speed * 2 * Math.PI * 0.55; advancing = true; }
  else if (anim.stepOnce) { anim.simPhase += 2 * Math.PI * 0.08; anim.stepOnce = false; advancing = true; }
  if (advancing && nSources === 2 && !coherent) anim.phi2 += (Math.random() * 2 - 1) * 0.22;
  drawAll(cv);
  maybeUpdateResults(now);
  anim.raf = requestAnimationFrame(loop);
}

// Build the list of wave emitters (real sources + illustrative reflector images).
function buildEmitters(ax, ay, reflX, k) {
  const ems = [];
  const dirs = nSources === 2
    ? [[thetaDeg, 0], [theta2Deg, coherent ? relPhaseDeg * D2R : anim.phi2]]
    : [[thetaDeg, 0]];
  for (const [th, phi0] of dirs) {
    if (nearField) {
      const R = srcDistPx, sx = ax + Math.sin(th * D2R) * R, sy = ay - Math.cos(th * D2R) * R;
      ems.push({ near: true, sx, sy, amp: 1, phi0, ref: R, k });
      if (reflectorOn) ems.push({ near: true, sx: 2 * reflX - sx, sy, amp: reflCoeff, phi0, ref: R, k, img: true });
    } else {
      const ux = Math.sin(th * D2R), uy = Math.cos(th * D2R);
      ems.push({ near: false, cx: -k * ux, cy: k * uy, amp: 1, phi0 });     // plane wave toward array
      if (reflectorOn) ems.push({ near: false, cx: k * ux, cy: k * uy, amp: reflCoeff, phi0: phi0 - 2 * k * ux * reflX, img: true });
    }
  }
  return ems;
}

function elementPhasors(ems, ax, ay, dPx) {
  const out = [];
  for (let n = 0; n < nElem; n++) {
    const px = ax + (n - (nElem - 1) / 2) * dPx, py = ay;
    let re = 0, im = 0;
    for (const e of ems) {
      let phi, a;
      if (e.near) { const dx = px - e.sx, dy = py - e.sy, d = Math.hypot(dx, dy); phi = e.k * d + e.phi0; a = e.amp * clamp(e.ref / Math.max(d, e.ref * 0.35), 0, 1.6); }
      else { phi = e.cx * px + e.cy * py + e.phi0; a = e.amp; }
      re += a * Math.cos(phi); im += a * Math.sin(phi);
    }
    out.push({ re, im, x: px, y: py });
  }
  return out;
}

function drawAll(cv) {
  const c = anim.c2d, dpr = window.devicePixelRatio || 1, H = 470;
  const cssW = Math.max(480, cv.clientWidth || 640);
  if (anim.cssW !== cssW) { cv.width = Math.round(cssW * dpr); cv.height = Math.round(H * dpr); anim.cssW = cssW; }
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.clearRect(0, 0, cssW, H);
  anim.cur = {};
  const pad = 12;
  const fieldW = Math.round(cssW * 0.60) - pad;
  const field = { x: pad, y: 30, w: fieldW - pad, h: 258 };
  const phas = { x: field.x + field.w + pad * 1.4, y: 30, w: cssW - (field.x + field.w + pad * 1.4) - pad, h: 258 };
  const strip = { x: pad, y: H - 150, w: cssW - 2 * pad, h: 138 };

  const k = 2 * Math.PI / lambdaPx, dPx = dLambda * lambdaPx;
  const ax = field.x + field.w / 2, ay = field.y + field.h - 26;
  const reflX = field.x + field.w - 26;
  const ems = buildEmitters(ax, ay, reflX, k);

  drawField(c, field, ems);
  drawArray(c, field, ax, ay, dPx, reflX);
  const phasors = elementPhasors(ems, ax, ay, dPx);
  drawPhasors(c, phas, phasors);
  drawMeasurement(c, strip, phasors);

  anim.cur.theoryAF = (nSources === 1 && !nearField) ? arrayFactor(nElem, dLambda, thetaDeg).mag / nElem : null;
  drawOverlays(c, field, phas, strip);
}

function drawField(c, R, ems) {
  const CELL = 5;
  const cols = Math.max(2, Math.round(R.w / CELL)), rows = Math.max(2, Math.round(R.h / CELL));
  const offc = anim.offc, off = anim.off;
  if (offc.width !== cols || offc.height !== rows) { offc.width = cols; offc.height = rows; }
  const img = off.createImageData(cols, rows), data = img.data, sp = anim.simPhase;
  let norm = 0; for (const e of ems) norm += e.amp * (e.near ? 1.3 : 1); norm = Math.max(1, norm);
  for (let j = 0; j < rows; j++) {
    const py = R.y + (j + 0.5) * R.h / rows;
    for (let i = 0; i < cols; i++) {
      const px = R.x + (i + 0.5) * R.w / cols;
      let v = 0;
      for (const e of ems) {
        let phi, a;
        if (e.near) { const dx = px - e.sx, dy = py - e.sy, d = Math.sqrt(dx * dx + dy * dy); phi = e.k * d + e.phi0; a = e.amp * clamp(e.ref / Math.max(d, e.ref * 0.35), 0, 1.6); }
        else { phi = e.cx * px + e.cy * py + e.phi0; a = e.amp; }
        v += a * Math.cos(phi - sp);
      }
      v = clamp(v / norm, -1, 1);
      const idx = (j * cols + i) * 4;
      let r, g, b;
      if (v >= 0) { const t = v; r = 15 + 64 * t; g = 20 + 189 * t; b = 30 + 167 * t; }   // teal crest
      else { const t = -v; r = 15 + 75 * t; g = 20 + 149 * t; b = 30 + 225 * t; }          // blue trough
      data[idx] = r; data[idx + 1] = g; data[idx + 2] = b; data[idx + 3] = 255;
    }
  }
  off.putImageData(img, 0, 0);
  c.save(); c.beginPath(); c.rect(R.x, R.y, R.w, R.h); c.clip();
  c.imageSmoothingEnabled = true; c.drawImage(offc, 0, 0, cols, rows, R.x, R.y, R.w, R.h); c.restore();
  c.strokeStyle = "#1e2b3a"; c.lineWidth = 1; c.strokeRect(R.x + 0.5, R.y + 0.5, R.w - 1, R.h - 1);
}

function sun(c, x, y, col) {
  c.beginPath(); c.arc(x, y, 6, 0, 7); c.fillStyle = col; c.shadowColor = col; c.shadowBlur = 12; c.fill(); c.shadowBlur = 0;
}
function arrow(c, x0, y0, x1, y1, col) {
  const a = Math.atan2(y1 - y0, x1 - x0);
  c.strokeStyle = col; c.lineWidth = 1.2; c.globalAlpha = 0.5;
  c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, y1); c.stroke();
  c.beginPath(); c.moveTo(x1, y1); c.lineTo(x1 - 7 * Math.cos(a - 0.4), y1 - 7 * Math.sin(a - 0.4));
  c.lineTo(x1 - 7 * Math.cos(a + 0.4), y1 - 7 * Math.sin(a + 0.4)); c.closePath(); c.fillStyle = col; c.fill();
  c.globalAlpha = 1;
}

function drawArray(c, R, ax, ay, dPx, reflX) {
  if (reflectorOn) {
    c.save(); c.setLineDash([5, 5]); c.strokeStyle = "rgba(122,162,196,.85)"; c.lineWidth = 2;
    c.beginPath(); c.moveTo(reflX, R.y + 4); c.lineTo(reflX, R.y + R.h - 4); c.stroke(); c.restore();
    c.fillStyle = "rgba(122,162,196,.9)"; c.font = "9px -apple-system,sans-serif";
    c.fillText("reflector (illustrative)", reflX - 104, R.y + 14);
  }
  const dirs = nSources === 2 ? [thetaDeg, theta2Deg] : [thetaDeg];
  dirs.forEach((th, i) => {
    const col = i === 0 ? "#ffd166" : "#f2a45b";
    if (nearField) { const Rr = srcDistPx; sun(c, ax + Math.sin(th * D2R) * Rr, ay - Math.cos(th * D2R) * Rr, col); }
    else {
      const edgeY = R.y + 16, dist = (ay - edgeY) / Math.max(0.2, Math.cos(th * D2R));
      const sx = clamp(ax + Math.sin(th * D2R) * dist, R.x + 12, R.x + R.w - 12);
      const sy = Math.max(R.y + 13, ay - Math.cos(th * D2R) * dist);
      sun(c, sx, sy, col); arrow(c, sx, sy + 9, ax, ay - 34, col);
    }
  });
  c.strokeStyle = "rgba(79,209,197,.35)"; c.lineWidth = 1.5;
  c.beginPath(); c.moveTo(ax - nElem * dPx / 2 - 6, ay); c.lineTo(ax + nElem * dPx / 2 + 6, ay); c.stroke();
  for (let n = 0; n < nElem; n++) {
    const px = ax + (n - (nElem - 1) / 2) * dPx;
    c.beginPath(); c.arc(px, ay, 4.2, 0, 7); c.fillStyle = "#4fd1c5"; c.shadowColor = "#4fd1c5"; c.shadowBlur = 8; c.fill(); c.shadowBlur = 0;
    c.strokeStyle = "rgba(8,12,18,.8)"; c.lineWidth = 1; c.stroke();
  }
}

function drawPhasors(c, R, phasors) {
  c.fillStyle = "rgba(12,17,25,.5)"; c.fillRect(R.x, R.y, R.w, R.h);
  c.strokeStyle = "#1e2b3a"; c.strokeRect(R.x + 0.5, R.y + 0.5, R.w - 1, R.h - 1);
  const cx = R.x + R.w / 2, cy = R.y + R.h / 2, Rr = Math.min(R.w, R.h) / 2 - 16, sp = anim.simPhase;
  c.strokeStyle = "rgba(45,64,83,.7)"; c.lineWidth = 1; c.beginPath(); c.arc(cx, cy, Rr, 0, 7); c.stroke();
  c.strokeStyle = "rgba(45,64,83,.4)"; c.beginPath();
  c.moveTo(cx - Rr, cy); c.lineTo(cx + Rr, cy); c.moveTo(cx, cy - Rr); c.lineTo(cx, cy + Rr); c.stroke();
  const s = Rr / Math.max(1, nElem), denom = Math.max(1, nElem - 1);
  let px = cx, py = cy, sumx = 0, sumy = 0;
  for (let n = 0; n < nElem; n++) {
    const re = phasors[n].re + randn() * noise, im = phasors[n].im + randn() * noise;
    const dx = re * Math.cos(sp) + im * Math.sin(sp), dy = im * Math.cos(sp) - re * Math.sin(sp); // × e^{-i·simPhase}
    const ex = px + dx * s, ey = py - dy * s; sumx += dx; sumy += dy;
    const hue = n / denom;
    c.strokeStyle = `rgba(${Math.round(79 + 97 * hue)},${Math.round(209 - 86 * hue)},${Math.round(197 + 58 * hue)},.9)`;
    c.lineWidth = 2; c.beginPath(); c.moveTo(px, py); c.lineTo(ex, ey); c.stroke();
    px = ex; py = ey;
  }
  c.strokeStyle = "#4fd1c5"; c.lineWidth = 3; c.beginPath(); c.moveTo(cx, cy); c.lineTo(px, py); c.stroke();
  c.beginPath(); c.arc(px, py, 3, 0, 7); c.fillStyle = "#4fd1c5"; c.fill();
  anim.cur.resN = Math.hypot(sumx, sumy) / nElem;
}

function drawMeasurement(c, R, phasors) {
  c.fillStyle = "rgba(12,17,25,.6)"; c.fillRect(R.x, R.y, R.w, R.h);
  c.strokeStyle = "#1e2b3a"; c.strokeRect(R.x + 0.5, R.y + 0.5, R.w - 1, R.h - 1);
  let sr = 0, si = 0; for (const p of phasors) { sr += p.re; si += p.im; } sr /= nElem; si /= nElem;
  const sp = anim.simPhase;
  const sample = (sr * Math.cos(sp) + si * Math.sin(sp)) + randn() * noise * 0.14;
  const maxN = Math.min(300, Math.floor(R.w));
  anim.trace.push(sample); while (anim.trace.length > maxN) anim.trace.shift();
  const env = Math.hypot(sr, si), mid = R.y + R.h / 2, sc = (R.h / 2 - 10) / 1.15;
  c.strokeStyle = "rgba(45,64,83,.8)"; c.lineWidth = 1; c.beginPath(); c.moveTo(R.x + 4, mid); c.lineTo(R.x + R.w - 4, mid); c.stroke();
  c.strokeStyle = "rgba(242,180,91,.5)"; c.setLineDash([4, 4]); c.beginPath();
  c.moveTo(R.x + 4, mid - env * sc); c.lineTo(R.x + R.w - 4, mid - env * sc);
  c.moveTo(R.x + 4, mid + env * sc); c.lineTo(R.x + R.w - 4, mid + env * sc); c.stroke(); c.setLineDash([]);
  c.strokeStyle = "#5aa9ff"; c.lineWidth = 1.6; c.beginPath();
  const n = anim.trace.length;
  for (let i = 0; i < n; i++) {
    const x = R.x + 4 + (R.w - 8) * i / Math.max(1, maxN - 1), y = mid - clamp(anim.trace[i], -1.15, 1.15) * sc;
    if (i === 0) c.moveTo(x, y); else c.lineTo(x, y);
  }
  c.stroke();
  anim.cur.env = env;
}

function drawOverlays(c, field, phas, strip) {
  c.fillStyle = "#9fb2c4"; c.font = "10px -apple-system,sans-serif";
  c.fillText("WAVEFRONTS · source → array (scalar field, illustrative)", field.x + 4, field.y - 8);
  c.fillText("PER-ELEMENT PHASORS → resultant", phas.x + 4, phas.y - 8);
  c.fillText("COMBINED RECEIVER OUTPUT  Re(Σ xₙ)/N", strip.x + 4, strip.y - 8);
  if (advanced) {
    c.fillStyle = "rgba(8,12,18,.62)"; c.fillRect(field.x + 4, field.y + 4, 196, 90);
    c.fillStyle = "#dbe6f0"; c.font = '10px "SF Mono",monospace';
    const lines = [
      `λ = ${lambdaPx.toFixed(0)} px    d = ${dLambda.toFixed(2)} λ`,
      `θ₁ = ${thetaDeg.toFixed(0)}°  ${nSources === 2 ? "θ₂ = " + theta2Deg.toFixed(0) + "°" : ""}`,
      `inter-elem φ = ${(360 * dLambda * Math.sin(thetaDeg * D2R)).toFixed(0)}°`,
      `alias / grating dirs = ${gratingLobes(dLambda, thetaDeg)}`,
      `|AF|/N  (theory) = ${anim.cur.theoryAF == null ? "n/a" : anim.cur.theoryAF.toFixed(2)}`,
      `|y|/N  (measured) = ${(anim.cur.resN || 0).toFixed(2)}`,
      `${nearField ? "near field (spherical)" : "far field (plane)"}`,
    ];
    lines.forEach((t, i) => c.fillText(t, field.x + 10, field.y + 20 + i * 12));
  } else {
    c.fillStyle = "#4fd1c5"; c.font = '11px "SF Mono",monospace';
    c.fillText(`amplitude ≈ ${(anim.cur.resN || 0).toFixed(2)}  of ${nElem}`, strip.x + 8, strip.y + 16);
  }
}

function maybeUpdateResults(now) {
  if (!anim.live) return;
  if (now - (anim.lastRes || 0) < 150) return; anim.lastRes = now;
  const L = anim.live, cur = anim.cur;
  if (L.res) L.res.textContent = (cur.resN || 0).toFixed(3);
  if (L.af) L.af.textContent = cur.theoryAF == null ? "n/a (multi-src / near)" : cur.theoryAF.toFixed(3);
  if (L.alias) { const g = gratingLobes(dLambda, thetaDeg); L.alias.textContent = String(g); L.alias.classList.toggle("hi", g > 0); }
  if (L.phase) L.phase.textContent = (360 * dLambda * Math.sin(thetaDeg * D2R)).toFixed(0) + "°";
  if (L.noise) L.noise.textContent = noise.toFixed(2);
}

export const wavePhysicsLab = {
  id: "wavephysics", name: "Wave Physics", icon: "🌊", tag: "interference & aliasing",
  section: "DESIGN", mode: "plots", flagship: false, params: {},
  _metro: null,

  applyParams(p) {
    if (p.lambdaPx != null) lambdaPx = p.lambdaPx;
    if (p.dLambda != null) dLambda = p.dLambda;
    if (p.thetaDeg != null) thetaDeg = p.thetaDeg;
    if (p.nElem != null) nElem = p.nElem;
    if (p.nSources != null) nSources = p.nSources;
    if (p.nearField != null) nearField = p.nearField;
    if (p.noise != null) noise = p.noise;
  },

  async panel(ctx) {
    if (!this._metro) { try { this._metro = await loadMetrology(); } catch (e) { this._metro = null; } }
    const p = clear(ctx.els.params);
    p.append(labHeader("Wave Physics Playground",
      "A scalar-wave sandbox: watch wavefronts reach a small receive array, the per-element phasors, and the combined receiver output — all live.",
      { testGroup: "wavephysics" }));
    p.append(provLegend(["theory", "synthetic", "illustrative", "real"]));
    p.append(note("Simplified 2-D SCALAR-wave teaching model — NOT a full electromagnetic simulation (no polarization, vector fields, or proper boundary conditions). The field map, wavefronts and reflector are illustrative; the array-factor, null and grating-lobe numbers are exact closed-form physics."));
    p.append(el("div", { class: "row" }, [provChip("illustrative", "field map & reflector"), provChip("theory", "array factor / nulls")]));

    // --- Wave ---
    p.append(h("Wave"));
    const fnote = note("");
    const syncNote = () => {
      fnote.textContent = `1 λ ≈ ${lambdaPx.toFixed(0)} px. Scaled to the project's 1090 MHz carrier (λ = ${SYS.lambda_m.toFixed(3)} m), the ${dLambda.toFixed(2)} λ spacing is ≈ ${(dLambda * SYS.lambda_m * 100).toFixed(1)} cm.`;
    };
    p.append(slider("Wavelength λ", { min: 28, max: 120, step: 2, value: lambdaPx, unit: "px", fmt: (v) => (+v).toFixed(0) }, (v) => { lambdaPx = v; syncNote(); }));
    p.append(slider("Elements N", { min: 2, max: 8, step: 1, value: nElem }, (v) => { nElem = Math.round(v); }));
    const spnote = note("");
    const syncSpace = () => {
      const g = gratingLobes(dLambda, thetaDeg);
      spnote.textContent = g > 0
        ? `d = ${dLambda.toFixed(2)} λ > λ/2 → spatial aliasing: ${g} ambiguous direction(s) look identical to the array (grating lobe).`
        : `d = ${dLambda.toFixed(2)} λ ≤ λ/2 → no spatial aliasing: the source direction is unambiguous.`;
      spnote.classList.toggle("warn", g > 0);
    };
    p.append(slider("Element spacing d", { min: 0.1, max: 1.5, step: 0.05, value: dLambda, unit: "λ", fmt: (v) => (+v).toFixed(2) }, (v) => { dLambda = v; syncSpace(); }));
    p.append(spnote); syncSpace();
    p.append(fnote); syncNote();

    // --- Source(s) ---
    p.append(h("Source"));
    p.append(slider("Direction θ₁", { min: -80, max: 80, step: 1, value: thetaDeg, unit: "°" }, (v) => { thetaDeg = v; syncSpace(); }));
    p.append(el("div", { class: "field" }, [el("label", {}, ["Count"]),
      segmented([{ value: 1, label: "1 source" }, { value: 2, label: "2 sources" }], nSources, (v) => { nSources = v; this.panel(ctx); })]));
    if (nSources === 2) {
      p.append(slider("Direction θ₂", { min: -80, max: 80, step: 1, value: theta2Deg, unit: "°" }, (v) => { theta2Deg = v; }));
      p.append(el("div", { class: "field" }, [el("label", {}, ["Coherence"]),
        segmented([{ value: "coh", label: "Coherent" }, { value: "inc", label: "Incoherent" }], coherent ? "coh" : "inc", (v) => { coherent = v === "coh"; this.panel(ctx); })]));
      if (coherent) {
        p.append(el("div", { class: "field" }, [el("label", {}, ["Interfere"]),
          segmented([{ value: 0, label: "Constructive" }, { value: 180, label: "Destructive" }], relPhaseDeg === 180 ? 180 : 0, (v) => { relPhaseDeg = v; this.panel(ctx); })]));
        p.append(slider("Relative phase", { min: 0, max: 360, step: 5, value: relPhaseDeg, unit: "°" }, (v) => { relPhaseDeg = v; }));
        p.append(note("Two coherent sources add as PHASORS: 0° → amplitudes add (bright), 180° → they cancel (null). Incoherent sources instead add in POWER and the resultant jitters."));
      } else {
        p.append(note("Incoherent: source 2 carries an independent, drifting phase, so the combined output fluctuates and no stable interference pattern forms — power, not amplitude, adds on average."));
      }
    }

    // --- Propagation ---
    p.append(h("Propagation"));
    p.append(el("div", { class: "field" }, [el("label", {}, ["Field"]),
      segmented([{ value: "far", label: "Far field" }, { value: "near", label: "Near field" }], nearField ? "near" : "far", (v) => { nearField = v === "near"; this.panel(ctx); })]));
    if (nearField) {
      p.append(slider("Source range", { min: 50, max: 240, step: 5, value: srcDistPx, unit: "px" }, (v) => { srcDistPx = v; }));
      p.append(note("Near field: wavefronts are curved (spherical) and elements see an amplitude taper + wavefront curvature, so the plane-wave array factor no longer applies exactly."));
    } else {
      p.append(note("Far field: the source is many wavelengths away, so wavefronts arrive essentially planar and the closed-form array factor holds."));
    }

    // --- Reflector (illustrative) ---
    p.append(h("Reflector"));
    const rtog = el("button", { class: "btn sm" + (reflectorOn ? " on" : ""), text: reflectorOn ? "reflector: on" : "reflector: off" });
    rtog.addEventListener("click", () => { reflectorOn = !reflectorOn; this.panel(ctx); });
    p.append(el("div", { class: "row" }, [rtog, provChip("illustrative")]));
    if (reflectorOn) {
      p.append(slider("Reflection", { min: 0, max: 0.95, step: 0.05, value: reflCoeff, fmt: (v) => (+v).toFixed(2) }, (v) => { reflCoeff = v; }));
      p.append(note("A toy vertical mirror adds an image wave. This is ILLUSTRATIVE only — a real reflection involves material, polarization and angle-dependent coefficients this model ignores."));
    }

    // --- Noise ---
    p.append(h("Noise"));
    p.append(slider("Noise σ", { min: 0, max: 1, step: 0.02, value: noise, fmt: (v) => (+v).toFixed(2) }, (v) => { noise = v; }));
    p.append(note("Adds independent complex noise to each element before the combine — watch the phasor tips scatter and the resultant blur as σ rises."));

    // --- Transport + view ---
    p.append(h("Playback"));
    const play = el("button", { class: "btn sm" + (running ? " on" : ""), text: running ? "⏸ Pause" : "▶ Play" });
    play.addEventListener("click", () => { running = !running; play.textContent = running ? "⏸ Pause" : "▶ Play"; play.classList.toggle("on", running); });
    const step = el("button", { class: "btn sm", text: "⏭ Step" });
    step.addEventListener("click", () => { anim.stepOnce = true; });
    p.append(el("div", { class: "row" }, [play, step]));
    p.append(slider("Slow-motion", { min: 0.05, max: 2, step: 0.05, value: speed, unit: "×", fmt: (v) => (+v).toFixed(2) }, (v) => { speed = v; }));
    p.append(el("div", { class: "field" }, [el("label", {}, ["View"]),
      segmented([{ value: "simple", label: "Simple" }, { value: "adv", label: "Advanced (numeric)" }], advanced ? "adv" : "simple", (v) => { advanced = v === "adv"; })]));
  },

  update(ctx) {
    const host = ctx.els.plotHost;
    if (!anim.canvas || !anim.canvas.isConnected) buildCanvas(host);
    this.buildResults(ctx);
  },

  buildResults(ctx) {
    const r = clear(ctx.els.results);
    r.append(h("Live measurement"));
    const mk = (label) => { const v = el("span", { class: "d-val" }); r.append(el("div", { class: "datum" }, [el("span", { class: "d-label", text: label }), v])); return v; };
    anim.live = {};
    anim.live.res = mk("Combined |y|/N  (measured · synth)");
    anim.live.af = mk("|AF|/N  (closed-form · theory)");
    anim.live.alias = mk("Alias / grating directions");
    anim.live.phase = mk("Inter-element phase");
    anim.live.noise = mk("Injected noise σ");
    r.append(el("div", { class: "row" }, [provChip("synthetic", "measured"), provChip("theory", "closed-form")]));
    r.append(expl("How this maps to a real interferometer",
      "Each element samples the same wave with a geometric delay set by its position and the arrival angle. The combine is a broadside summing beamformer: the per-element phasors add tip-to-tail, so aligned phasors (broadside, or a steered main lobe) give a long resultant and opposed phasors give a null. Spacing above λ/2 lets a second arrival angle produce the identical phasor set — that is the grating-lobe ambiguity, the same one that limits real sparse arrays."));
    const fr = el("div", { class: "note" });
    r.append(fr);
    const fill = (m) => {
      const coh = m ? datum(m, "coherence.perburst_median") : null;
      fr.innerHTML = "";
      fr.append(provChip("real"), document.createTextNode(
        ` For scale, from the real 2-channel 1090 MHz campaign: per-burst coherence ≈ ${coh ? coh.v.toFixed(2) : "…"} at λ = ${SYS.lambda_m.toFixed(3)} m. This playground is first-principles physics, not that measurement.`));
    };
    if (this._metro) fill(this._metro);
    else { fill(null); loadMetrology().then((m) => { this._metro = m; fill(m); }).catch(() => {}); }
  },

  deactivate() {
    if (anim.raf) cancelAnimationFrame(anim.raf);
    anim.raf = 0; anim.canvas = null; anim.c2d = null; anim.live = null;
  },
};
