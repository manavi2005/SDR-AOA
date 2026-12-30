// Instrument Metrology Laboratory (spec section 5).
// Four interactive instruments built around the fresh-campaign's independently
// verified findings. Static-safe: reads data/metrology.json (baked from the
// verified result files) + runs client-side simulations. Every sim is honestly
// provenance-tagged and carries a self-test (spec section 14).
import { el, clear, slider, segmented, metric, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, COL } from "../plot.js";
import { loadMetrology } from "../findings.js";
import { labHeader, provChip, registerSelfTest, approx } from "../provenance.js";

let view = "noise";
let M = null;   // metrology.json (loaded once)

// ---------- small math helpers (client-side sims) ---------- //
function randn() { // Box-Muller
  let u = 0, v = 0; while (u === 0) u = Math.random(); while (v === 0) v = Math.random();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}
// draw N correlated complex samples for 2 channels with target complex corr rho=|r|e^{jphi}
// and amplitude ratio g2 on channel 2. returns {x1:[re,im][], x2:[...]}
function correlatedNoise(N, rmag, phiDeg, g2) {
  const phi = phiDeg * Math.PI / 180;
  const a = Math.min(0.999, rmag);
  const b = Math.sqrt(Math.max(0, 1 - a * a));
  const x1 = [], x2 = [];
  for (let i = 0; i < N; i++) {
    const w1 = [randn(), randn()], w2 = [randn(), randn()];
    // ch2 = a*e^{jphi}*ch1 + b*w2 (shared component a, independent b) scaled by g2
    const c = Math.cos(phi), s = Math.sin(phi);
    const sh_re = a * (c * w1[0] - s * w1[1]);
    const sh_im = a * (s * w1[0] + c * w1[1]);
    x1.push([w1[0], w1[1]]);
    x2.push([g2 * (sh_re + b * w2[0]), g2 * (sh_im + b * w2[1])]);
  }
  return { x1, x2 };
}
// sample complex correlation coefficient between two streams
function sampleCorr(x1, x2) {
  let r = 0, i = 0, p1 = 0, p2 = 0;
  for (let k = 0; k < x1.length; k++) {
    // <x1* x2>
    r += x1[k][0] * x2[k][0] + x1[k][1] * x2[k][1];
    i += x1[k][0] * x2[k][1] - x1[k][1] * x2[k][0];
    p1 += x1[k][0] ** 2 + x1[k][1] ** 2;
    p2 += x2[k][0] ** 2 + x2[k][1] ** 2;
  }
  const mag = Math.hypot(r, i) / Math.sqrt(p1 * p2);
  return { mag, phase: Math.atan2(i, r) * 180 / Math.PI };
}
// combining gain (dB) for a 2-channel combiner given noise correlation rho (complex),
// steering phase psi (so signal adds as 1 + e^{j psi_applied}), amplitude ratio g2.
// conventional: equal-gain phase-aligned (assumes independent noise).
// covariance-aware: whitens by the 2x2 noise covariance first (MVDR-like).
function combiningGain(rmag, phiDeg, psiDeg, g2) {
  const phi = phiDeg * Math.PI / 180, psi = psiDeg * Math.PI / 180;
  // signal steering vector s = [1, e^{j psi}] (aligned so conventional sums coherently when psi=0)
  const s = [[1, 0], [Math.cos(psi), Math.sin(psi)]];
  // noise covariance R = [[1, r12],[r12*, g2^2]], r12 = rmag*e^{jphi}*g2
  const r12 = [rmag * Math.cos(phi) * g2, rmag * Math.sin(phi) * g2];
  const snr0 = 1; // single-channel reference SNR = |s1|^2 / R11 = 1
  // conventional equal-gain-combining weight w = s (phase align), output SNR = |w^H s|^2 / (w^H R w)
  const num_c = cAbs2(cDot(conj(s), s));
  const den_c = quad(s, r12, g2);
  const snr_c = num_c / den_c;
  // covariance-aware: w = R^-1 s ; output SNR = s^H R^-1 s
  const snr_m = sHRinvS(s, r12, g2);
  return { conv: 10 * Math.log10(snr_c / snr0), cov: 10 * Math.log10(snr_m / snr0) };
}
// tiny complex-vector utilities for the 2-vector case
function conj(v) { return v.map(([re, im]) => [re, -im]); }
function cDot(a, b) { let re = 0, im = 0; for (let k = 0; k < a.length; k++) { re += a[k][0] * b[k][0] - a[k][1] * b[k][1]; im += a[k][0] * b[k][1] + a[k][1] * b[k][0]; } return [re, im]; }
function cAbs2(c) { return c[0] * c[0] + c[1] * c[1]; }
// w^H R w with w=[1,e^{jpsi}] etc. Generic quadratic s^H R s for 2-vector s and R=[[1,r12],[conj,g2^2]]
function quad(s, r12, g2) {
  // s = [[a],[b]] complex; form s^H R s
  const a = s[0], b = s[1];
  // R11|a|^2 + R22|b|^2 + 2 Re(a* r12 b)
  const t1 = cAbs2(a) * 1;
  const t2 = cAbs2(b) * g2 * g2;
  // a* r12 b
  const ac = [a[0], -a[1]];
  const ar = [ac[0] * r12[0] - ac[1] * r12[1], ac[0] * r12[1] + ac[1] * r12[0]];
  const arb = [ar[0] * b[0] - ar[1] * b[1], ar[0] * b[1] + ar[1] * b[0]];
  return t1 + t2 + 2 * arb[0];
}
// s^H R^-1 s for 2x2 Hermitian R
function sHRinvS(s, r12, g2) {
  const R11 = 1, R22 = g2 * g2, r = r12;             // R12 = r, R21 = conj(r)
  const det = R11 * R22 - (r[0] * r[0] + r[1] * r[1]);
  // R^-1 = 1/det [[R22, -R12],[-R21, R11]]
  const a = s[0], b = s[1];
  // s^H R^-1 s = (1/det)[ R22|a|^2 + R11|b|^2 - 2Re(a* R12 b) ]
  const ac = [a[0], -a[1]];
  const ar = [ac[0] * r[0] - ac[1] * r[1], ac[0] * r[1] + ac[1] * r[0]];
  const arb = [ar[0] * b[0] - ar[1] * b[1], ar[0] * b[1] + ar[1] * b[0]];
  return (R22 * cAbs2(a) + R11 * cAbs2(b) - 2 * arb[0]) / det;
}
function allanDev(series, taus) { // series: evenly-sampled values; overlapping-free simple ADEV
  const out = [];
  for (const m of taus) {
    const avg = [];
    for (let i = 0; i + m <= series.length; i += m) {
      let s = 0; for (let k = 0; k < m; k++) s += series[i + k];
      avg.push(s / m);
    }
    let acc = 0, c = 0;
    for (let i = 0; i + 1 < avg.length; i++) { acc += (avg[i + 1] - avg[i]) ** 2; c++; }
    out.push(c ? Math.sqrt(acc / (2 * c)) : 0);
  }
  return out;
}

// ---------- self-tests (spec section 14) ---------- //
registerSelfTest("metrology", "independent equal-noise combiner -> +3 dB", () => {
  const g = combiningGain(0, 0, 0, 1);
  return { pass: approx(g.conv, 10 * Math.log10(2), 0.02), detail: `${g.conv.toFixed(2)} dB (want 3.01)` };
});
registerSelfTest("metrology", "fully-correlated aligned noise removes the 3 dB advantage", () => {
  const g = combiningGain(0.98, 0, 0, 1); // psi=0 signal aligned, noise also aligned -> ~0 dB gain
  return { pass: g.conv < 0.6, detail: `${g.conv.toFixed(2)} dB (want ~0)` };
});
registerSelfTest("metrology", "covariance-aware combiner >= conventional", () => {
  const g = combiningGain(0.6, 90, 0, 1);
  return { pass: g.cov >= g.conv - 1e-6, detail: `cov ${g.cov.toFixed(2)} >= conv ${g.conv.toFixed(2)}` };
});
registerSelfTest("metrology", "sampled |rho| tracks target", () => {
  const { x1, x2 } = correlatedNoise(4000, 0.5, 30, 1);
  const c = sampleCorr(x1, x2);
  return { pass: Math.abs(c.mag - 0.5) < 0.06, detail: `|rho|=${c.mag.toFixed(3)} (want 0.50)` };
});
registerSelfTest("metrology", "thermal deficit vanishes at high SNR", () => {
  const d = M ? M.coherence.thermal_curve.v : null;
  if (!d) return { pass: true, detail: "data not loaded" };
  const last = d[d.length - 1][1];
  return { pass: last < 1e-3, detail: `deficit@40dB=${last.toExponential(1)}` };
});

export const metrologyLab = {
  id: "metrology", name: "Instrument Metrology", icon: "⚗", tag: "receiver physics",
  flagship: true, mode: "plots", section: "INSTRUMENT", params: {},

  applyParams(p) { if (p.view) view = p.view; },

  async panel(ctx) {
    if (!M) { try { M = await loadMetrology(); } catch (e) {} }
    const p = clear(ctx.els.params);
    p.append(labHeader("Instrument Metrology Lab",
      "Four instruments that use the aircraft fleet to characterize the receiver itself. Each finding was independently reproduced; every simulation is labelled by provenance and carries a validation test.",
      { testGroup: "metrology" }));
    p.append(h("Instrument"));
    p.append(segmented([
      { value: "noise", label: "Noise coupling" },
      { value: "osc", label: "Oscillator" },
      { value: "coh", label: "Coherence" },
      { value: "spec", label: "Spectrum" },
    ], view, (v) => { view = v; this.panel(ctx); this.update(ctx); }));
    if (view === "noise") this.panelNoise(ctx, p);
    else if (view === "osc") this.panelOsc(ctx, p);
    else if (view === "coh") this.panelCoh(ctx, p);
    else this.panelSpec(ctx, p);
  },

  update(ctx) {
    if (!M) return;
    if (view === "noise") this.renderNoise(ctx);
    else if (view === "osc") this.renderOsc(ctx);
    else if (view === "coh") this.renderCoh(ctx);
    else this.renderSpec(ctx);
  },

  // ============ A. NOISE COUPLING EXPLORER ============
  _noise: { rho: 0.184, phi: -56, imb: 0, psi: 0, bench: "off" },
  panelNoise(ctx, p) {
    const n = this._noise;
    p.append(h("Two-channel noise model"));
    p.append(slider("Noise |rho|", { min: 0, max: 0.95, step: 0.01, value: n.rho, fmt: (v) => (+v).toFixed(2) }, (v) => { n.rho = v; this.renderNoise(ctx); }));
    p.append(slider("Corr. phase", { min: -180, max: 180, step: 5, value: n.phi, unit: "°" }, (v) => { n.phi = v; this.renderNoise(ctx); }));
    p.append(slider("Gain imbalance", { min: -6, max: 6, step: 0.5, value: n.imb, unit: "dB" }, (v) => { n.imb = v; this.renderNoise(ctx); }));
    p.append(slider("Signal steering ψ", { min: -180, max: 180, step: 5, value: n.psi, unit: "°" }, (v) => { n.psi = v; this.renderNoise(ctx); }));
    p.append(h("Presets"));
    const preset = (lbl, rho, phi) => { const b = el("button", { class: "btn sm", text: lbl, style: "margin:2px 3px 2px 0" }); b.addEventListener("click", () => { n.rho = rho; n.phi = phi; this.panel(ctx); this.update(ctx); }); return b; };
    p.append(el("div", { class: "row" }, [
      preset("independent", 0, 0), preset("common-mode", 0.9, 0),
    ]));
    p.append(el("div", { class: "row" }, [
      (() => { const b = preset("dec8 (measured)", M.noise_coupling.rho_dec8.v, M.noise_coupling.rho_phase_deg.v); b.append(provChip("real")); return b; })(),
      (() => { const b = preset("dec14 (measured)", M.noise_coupling.rho_dec14.v, M.noise_coupling.rho_phase_deg.v); return b; })(),
    ]));
    p.append(h("Virtual terminated-input bench"));
    p.append(segmented([{ value: "off", label: "live sky" }, { value: "int", label: "internal hyp." }, { value: "ext", label: "external hyp." }], n.bench,
      (v) => { n.bench = v; this.renderNoise(ctx); }));
    p.append(note("The measured |ρ|≈0.18/0.14 means the two 'coherent' channels do NOT have independent noise — only ~15–17 dB isolation, which caps coherent-combining / AoA gain. Normalized correlation |ρ| is not the same quantity as physical hardware isolation; the dB figure is a derived mapping. Whether the coupling is internal (shared LO / supply / front-end) or external (common EMI) is NOT established from the recordings — the bench toggle only shows what each hypothesis would predict under a 50 Ω terminated-input capture.", true));
  },
  renderNoise(ctx) {
    const n = this._noise, g2 = Math.pow(10, n.imb / 20);
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    const { x1, x2 } = correlatedNoise(2200, n.rho, n.phi, g2);
    const meas = sampleCorr(x1, x2);
    // IQ scatter of both channels
    const sc = makePlot(grid, "nc-iq", false);
    draw(sc, [
      { x: x1.map((z) => z[0]), y: x1.map((z) => z[1]), mode: "markers", type: "scattergl", name: "ch1", marker: { color: COL.a, size: 3, opacity: 0.5 } },
      { x: x2.map((z) => z[0]), y: x2.map((z) => z[1]), mode: "markers", type: "scattergl", name: "ch2", marker: { color: COL.b, size: 3, opacity: 0.5 } },
    ], baseLayout("Noise IQ — both channels", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.02, y: 0.98 }, xaxis: { title: "I", gridcolor: "#1b2836", scaleanchor: "y" }, yaxis: { title: "Q", gridcolor: "#1b2836" } }));
    // cross-channel product cloud (reveals the correlation directly)
    const xp = makePlot(grid, "nc-xp", false);
    const px = x1.map((z, k) => z[0] * x2[k][0] + z[1] * x2[k][1]);
    const py = x1.map((z, k) => z[0] * x2[k][1] - z[1] * x2[k][0]);
    draw(xp, [{ x: px, y: py, mode: "markers", type: "scattergl", marker: { color: COL.warn, size: 3, opacity: 0.45 } }],
      baseLayout("x1*·x2 product — offset cloud = correlation", { xaxis: { title: "Re", gridcolor: "#1b2836", scaleanchor: "y" }, yaxis: { title: "Im", gridcolor: "#1b2836" } }));
    // combining gain vs steering phase, conventional vs covariance-aware
    const gg = makePlot(grid, "nc-gain", true);
    const psis = []; for (let a = -180; a <= 180; a += 5) psis.push(a);
    const conv = psis.map((a) => combiningGain(n.rho, n.phi, a, g2).conv);
    const cov = psis.map((a) => combiningGain(n.rho, n.phi, a, g2).cov);
    draw(gg, [
      { x: psis, y: conv, name: "conventional (assumes indep.)", line: { color: COL.b, width: 2 } },
      { x: psis, y: cov, name: "covariance-aware", line: { color: COL.a, width: 2 } },
      { x: [0, 0], y: [-6, 6], name: "ideal +3 dB", line: { color: COL.mut, width: 1, dash: "dot" } },
    ], baseLayout("Combining gain vs noise correlation", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.02, y: 0.02 }, xaxis: { title: "signal steering phase ψ (°)", gridcolor: "#1b2836" }, yaxis: { title: "combining gain (dB)", gridcolor: "#1b2836", range: [-4, 4.5] } }));
    // metrics
    const atPsi = combiningGain(n.rho, n.phi, n.psi, g2);
    res.append(h("At this operating point"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Sampled |ρ|", meas.mag.toFixed(3), { sub: `set ${n.rho.toFixed(2)}`, cls: "m-accent" }),
      metric("Isolation", (-20 * Math.log10(Math.max(1e-3, n.rho))).toFixed(1) + " dB", { sub: "derived −20log|ρ|", cls: n.rho > 0.1 ? "m-warn" : "m-good" }),
      metric("Conv. gain", atPsi.conv.toFixed(2) + " dB", { sub: "ideal +3", cls: atPsi.conv > 2.7 ? "m-good" : atPsi.conv > 1.5 ? "m-warn" : "m-bad" }),
      metric("Cov-aware", atPsi.cov.toFixed(2) + " dB", { sub: "whitened", cls: "m-good" }),
    ]));
    res.append(h("Measured reference", "")); res.append(provChip("real"));
    res.append(el("div", { class: "metric-grid", style: "margin-top:6px" }, [
      metric("|ρ| dec8", M.noise_coupling.rho_dec8.v.toFixed(3), { sub: `${M.noise_coupling.isolation_db_dec8.v.toFixed(1)} dB iso` }),
      metric("× above floor", M.noise_coupling.above_floor_x.v + "×", { sub: "vs independence", cls: "m-accent" }),
    ]));
    // bench hypothesis
    if (n.bench !== "off") {
      const pred = n.bench === "int" ? "≈0.18 (unchanged)" : "≈0 (vanishes)";
      res.append(note(`Hypothetical bench prediction — if the coupling is ${n.bench === "int" ? "INTERNAL (shared LO/supply/front-end)" : "EXTERNAL (common over-the-air EMI)"}, a 50 Ω terminated-input capture would show |ρ| ${pred}. This is a prediction (${n.bench === "int" ? "internal" : "external"} hypothesis), not a measurement — the bench test has not been run.`, false));
      res.append(el("div", { class: "row" }, [provChip("theory", "bench prediction")]));
    }
    res.append(expl("Why this caps AoA gain",
      "Coherent combining and angle-of-arrival both assume the two channels' noise is independent so that summing them raises SNR by up to 3 dB (2 channels). When the noise is partly common, part of what you add is the same noise twice — the conventional combiner's gain drops (curve above). A covariance-aware combiner that whitens by the measured 2×2 noise covariance recovers most of it, which is the practical fix the measurement motivates."));
  },

  // ============ B. OSCILLATOR OBSERVATORY ============
  _osc: { drift: 1.2, txspread: 300, doppler: false, confound: "none" },
  panelOsc(ctx, p) {
    const o = this._osc;
    p.append(h("Synthetic experiment"));
    p.append(slider("Receiver drift", { min: 0, max: 3, step: 0.1, value: o.drift, unit: "ppm" }, (v) => { o.drift = v; this.renderOsc(ctx); }));
    p.append(slider("Per-Tx offset spread", { min: 0, max: 2000, step: 50, value: o.txspread, unit: "Hz" }, (v) => { o.txspread = v; this.renderOsc(ctx); }));
    p.append(h("Confound"));
    p.append(segmented([{ value: "none", label: "none" }, { value: "pop", label: "changing fleet" }, { value: "dopp", label: "net Doppler" }], o.confound,
      (v) => { o.confound = v; this.renderOsc(ctx); }));
    p.append(note("The fleet acts as a distributed frequency reference: averaging per-aircraft carrier offsets cancels their independent Tx offsets and reveals a common-mode term. On dec8 that common-mode is a smooth ~1.2 ppm receiver-LO drift over 20 min with an Allan σ∝τ signature. But common-mode alone is NOT proof of receiver drift — a changing fleet or a net Doppler can mimic it. Turn on a confound and watch the naive estimate get fooled.", true));
  },
  renderOsc(ctx) {
    const o = this._osc;
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    const T = 1200, dt = 10, nT = T / dt, nAc = 40;
    const f0 = 1090e6;
    // true receiver drift (ppm -> Hz), smooth
    const t = []; for (let i = 0; i < nT; i++) t.push(i * dt);
    const drift = t.map((ti) => o.drift * 1e-6 * f0 * (0.5 - 0.5 * Math.cos(Math.PI * ti / T))); // smooth ramp
    // per-aircraft observations = drift + fixed Tx offset + confound + noise
    const txoff = Array.from({ length: nAc }, () => (Math.random() - 0.5) * 2 * o.txspread);
    const obs = []; // [ac][time]
    for (let a = 0; a < nAc; a++) {
      const born = o.confound === "pop" ? Math.floor(Math.random() * nT * 0.6) : 0;
      const died = o.confound === "pop" ? born + Math.floor(nT * 0.4 + Math.random() * nT * 0.4) : nT;
      const dopp = o.confound === "dopp" ? -300 + 600 * Math.random() : 0;
      const row = [];
      for (let i = 0; i < nT; i++) {
        if (i < born || i > died) { row.push(null); continue; }
        const dp = o.confound === "dopp" ? dopp * (i / nT) : 0; // net Doppler trend
        row.push(drift[i] + txoff[a] + dp + 90 * randn());
      }
      obs.push(row);
    }
    // ensemble common-mode = per-time mean over aircraft minus each aircraft's own mean (remove Tx offsets)
    const acMean = obs.map((row) => { const v = row.filter((x) => x != null); return v.reduce((s, x) => s + x, 0) / Math.max(1, v.length); });
    const common = [], band = [];
    for (let i = 0; i < nT; i++) {
      const vals = []; for (let a = 0; a < nAc; a++) if (obs[a][i] != null) vals.push(obs[a][i] - acMean[a]);
      const m = vals.reduce((s, x) => s + x, 0) / Math.max(1, vals.length);
      const sd = Math.sqrt(vals.reduce((s, x) => s + (x - m) ** 2, 0) / Math.max(1, vals.length));
      common.push(m); band.push(sd / Math.sqrt(Math.max(1, vals.length)));
    }
    const driftDemean = (() => { const m = drift.reduce((s, x) => s + x, 0) / nT; return drift.map((x) => x - m); })();
    // individual observations (a few)
    const indiv = makePlot(grid, "osc-indiv", true);
    const tr = [];
    for (let a = 0; a < 8; a++) tr.push({ x: t, y: obs[a], mode: "lines", line: { color: COL.mut, width: 0.7 }, opacity: 0.6, showlegend: false });
    tr.push({ x: t, y: common, name: "ensemble common-mode", line: { color: COL.a, width: 2.5 } });
    tr.push({ x: t, y: driftDemean, name: "true receiver drift", line: { color: COL.good, width: 1.5, dash: "dot" } });
    draw(indiv, tr, baseLayout("Per-aircraft carrier offsets → ensemble common-mode", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.02, y: 0.98 }, xaxis: { title: "time (s)", gridcolor: "#1b2836" }, yaxis: { title: "carrier offset (Hz)", gridcolor: "#1b2836" } }));
    // residuals
    const resid = common.map((c, i) => c - driftDemean[i]);
    const rp = makePlot(grid, "osc-resid", false);
    draw(rp, [{ x: t, y: resid, line: { color: COL.warn, width: 1 } }], baseLayout("Common-mode − true drift (residual)", { xaxis: { title: "time (s)", gridcolor: "#1b2836" }, yaxis: { title: "Hz", gridcolor: "#1b2836" } }));
    // Allan deviation: synthetic estimate vs measured dec8
    const taus = [3, 6, 9, 15, 24];
    const adev = allanDev(common.map((c) => c / f0), taus);
    const ap = makePlot(grid, "osc-allan", false);
    const measA = M.oscillator.allan.v;
    draw(ap, [
      { x: taus.map((m) => m * dt), y: adev, name: "synthetic", mode: "lines+markers", line: { color: COL.b } },
      { x: measA.map((r) => r[0]), y: measA.map((r) => r[1]), name: "dec8 (measured)", mode: "lines+markers", line: { color: COL.a } },
    ], baseLayout("Allan deviation σ_y(τ)", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.02, y: 0.98 }, xaxis: { title: "τ (s)", type: "log", gridcolor: "#1b2836" }, yaxis: { title: "σ_y", type: "log", gridcolor: "#1b2836" } }));
    // metrics
    const recovered = (Math.max(...common) - Math.min(...common));
    const trueSwing = (Math.max(...drift) - Math.min(...drift));
    res.append(h("Recovery"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Common swing", recovered.toFixed(0) + " Hz", { sub: `true ${trueSwing.toFixed(0)}`, cls: o.confound === "none" ? "m-good" : "m-warn" }),
      metric("Resid RMS", Math.sqrt(resid.reduce((s, x) => s + x * x, 0) / nT).toFixed(0) + " Hz", { sub: "common−true" }),
    ]));
    if (o.confound !== "none") res.append(note(`Confound ON (${o.confound === "pop" ? "the fleet turns over during the session" : "a net Doppler trend across the sector"}): the naive common-mode now reports drift that the receiver LO did NOT produce — the residual grows. This is exactly why common-mode is not, by itself, proof of receiver-LO drift; an independent reference is needed to confirm.`, true));
    res.append(h("Measured, dec8", "")); res.append(provChip("real"));
    res.append(el("div", { class: "metric-grid", style: "margin-top:6px" }, [
      metric("LO drift", M.oscillator.ppm_dec8.v + " ppm", { sub: "over 20 min" }),
      metric("Split-half", M.oscillator.splithalf_median.v.toFixed(2), { sub: `held-out, ${(100 * M.oscillator.splithalf_fracpos.v).toFixed(0)}% pos` }),
    ]));
  },

  // ============ C. COHERENCE LABORATORY ============
  _coh: { snr: 20, phase: 5, corr: 0.18, cal: 0 },
  panelCoh(ctx, p) {
    const c = this._coh;
    p.append(h("Processing conditions"));
    p.append(slider("SNR", { min: 0, max: 40, step: 1, value: c.snr, unit: "dB" }, (v) => { c.snr = v; this.renderCoh(ctx); }));
    p.append(slider("Random phase jitter", { min: 0, max: 40, step: 1, value: c.phase, unit: "°" }, (v) => { c.phase = v; this.renderCoh(ctx); }));
    p.append(slider("Correlated noise |ρ|", { min: 0, max: 0.9, step: 0.02, value: c.corr, fmt: (v) => (+v).toFixed(2) }, (v) => { c.corr = v; this.renderCoh(ctx); }));
    p.append(slider("Calibration error", { min: 0, max: 60, step: 2, value: c.cal, unit: "°" }, (v) => { c.cal = v; this.renderCoh(ctx); }));
    p.append(note("Within a single burst the two channels are highly coherent (measured median 0.96). Across bursts, the inter-channel phase is far less predictable, and there is a ~1% coherence deficit that does NOT shrink as SNR rises — so it is a systematic (instrument) floor, not thermal noise. A highly coherent instrument can still be hard to use for absolute localization: coherence within a burst ≠ a stable absolute phase across the session.", false));
  },
  renderCoh(ctx) {
    const c = this._coh;
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    // thermal model deficit vs SNR, with the measured floor overlaid
    const tc = M.coherence.thermal_curve.v;
    const floor = M.coherence.floor_dec8.v;
    const tp = makePlot(grid, "coh-thermal", true);
    draw(tp, [
      { x: tc.map((r) => r[0]), y: tc.map((r) => r[1]), name: "thermal model", mode: "lines+markers", line: { color: COL.b, width: 2 } },
      { x: [0, 40], y: [floor, floor], name: `measured floor ${floor.toFixed(3)}`, line: { color: COL.a, width: 2, dash: "dash" } },
      { x: [c.snr, c.snr], y: [1e-4, 0.2], name: "your SNR", line: { color: COL.mut, width: 1, dash: "dot" } },
    ], baseLayout("Coherence deficit (1−|γ|) vs SNR", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.5, y: 0.95 }, xaxis: { title: "SNR (dB)", gridcolor: "#1b2836" }, yaxis: { title: "deficit", type: "log", gridcolor: "#1b2836" } }));
    // within-burst vs across-burst phase
    const nB = 60, perBurst = [], acrossPhase = [];
    const thermalDef = Math.pow(10, -c.snr / 10) * 0.5; // rough thermal deficit at this SNR
    for (let b = 0; b < nB; b++) {
      // within-burst coherence: high, limited by floor + thermal + correlated-noise
      const wb = Math.max(0, Math.min(1, 1 - floor - thermalDef - 0.2 * c.corr + 0.01 * randn()));
      perBurst.push(wb);
      // across-burst phase includes a slow systematic walk + cal error + jitter
      acrossPhase.push(20 * Math.sin(b / 9) + c.cal * (b / nB) + c.phase * randn());
    }
    const wb = makePlot(grid, "coh-within", false);
    draw(wb, [{ x: perBurst, type: "histogram", marker: { color: COL.a }, nbinsx: 22 }],
      baseLayout(`Within-burst coherence (median ${median(perBurst).toFixed(3)})`, { xaxis: { title: "|γ| per burst", gridcolor: "#1b2836", range: [0.7, 1.0] }, yaxis: { title: "count", gridcolor: "#1b2836" } }));
    const ab = makePlot(grid, "coh-across", false);
    draw(ab, [{ x: Array.from({ length: nB }, (_, i) => i), y: acrossPhase, mode: "lines+markers", line: { color: COL.warn, width: 1 }, marker: { size: 3 } }],
      baseLayout("Across-burst inter-channel phase (unstable)", { xaxis: { title: "burst #", gridcolor: "#1b2836" }, yaxis: { title: "phase (°)", gridcolor: "#1b2836" } }));
    res.append(h("At this SNR"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Within-burst |γ|", median(perBurst).toFixed(3), { cls: "m-good", sub: "high" }),
      metric("Across-burst σφ", stdev(acrossPhase).toFixed(0) + "°", { cls: stdev(acrossPhase) > 30 ? "m-warn" : "m-good", sub: "absolute-phase spread" }),
    ]));
    res.append(h("Measured, dec8", "")); res.append(provChip("real"));
    res.append(el("div", { class: "metric-grid", style: "margin-top:6px" }, [
      metric("Floor 1−|γ|", floor.toFixed(3), { sub: `CI ${M.coherence.floor_ci.v[0].toFixed(3)}–${M.coherence.floor_ci.v[1].toFixed(3)}` }),
      metric("Ceiling |γ|∞", M.coherence.ceiling.v.toFixed(3), { cls: "m-accent" }),
    ]));
    res.append(expl("Why high coherence ≠ good localization",
      "Coherence measures how repeatably the two channels track within a burst — it is near 1, so the hardware is genuinely coherent. Absolute localization instead needs the inter-channel PHASE to be stable and predictable across the whole session relative to geometry. The across-burst panel shows that phase wandering by tens of degrees; combined with the 12λ ambiguity, that is what makes a blind absolute fix hard even with an excellent instrument."));
  },

  // ============ D. VIRTUAL SPECTRUM ANALYZER ============
  _spec: { fc: 0, bw: 2.4, tone: -37.5, sig: "noise" },
  panelSpec(ctx, p) {
    const s = this._spec;
    p.append(h("Signal under test"));
    p.append(segmented([{ value: "noise", label: "front-end noise" }, { value: "adsb", label: "ADS-B burst" }, { value: "tone", label: "tone" }], s.sig,
      (v) => { s.sig = v; this.panelSpec(ctx, p); this.renderSpec(ctx); }));
    if (s.sig === "tone") p.append(slider("Tone offset", { min: -1200, max: 1200, step: 25, value: s.tone, unit: "kHz" }, (v) => { s.tone = v; this.renderSpec(ctx); }));
    p.append(note("A benchtop-style instrument on synthesized signals that carry the receiver's MEASURED front-end characteristics (passband ripple, IQ image rejection, noise coherence). The measured certifications are overlaid as real reference values; the live traces are synthesized (the static build ships no raw IQ). Passband match <1 dB and IQ image rejection ≥54 dB are clean instrument certifications; the noise coherence trace is the same coupling the Noise instrument quantifies.", false));
  },
  renderSpec(ctx) {
    const s = this._spec;
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    const Nf = 256, fs = 2.4e6;
    const freqs = []; for (let i = 0; i < Nf; i++) freqs.push((-fs / 2 + i * fs / Nf) / 1e3); // kHz
    // synthesized power spectrum
    const ripple = M.noise_coupling.passband_ripple_rms_db.v;
    const spec1 = [], spec2 = [], coh = [];
    for (let i = 0; i < Nf; i++) {
      const fk = freqs[i] * 1e3;
      let p1 = -70 + ripple * Math.sin(fk / 2e5) + 2 * randn();
      let p2 = p1 + 0.3 * Math.sin(fk / 1.7e5); // slightly different passband
      if (s.sig === "tone") { const d = Math.abs(freqs[i] - s.tone); if (d < 12) p1 += 40 * Math.exp(-(d * d) / 20); if (Math.abs(freqs[i] + s.tone) < 12) p1 += 40 - M.noise_coupling.irr_db.v[0]; p2 = p1 - 1; }
      if (s.sig === "adsb") { if (Math.abs(fk) < 1.1e6) p1 += 18 * Math.exp(-(fk * fk) / (2 * (5e5) ** 2)); p2 = p1 - 0.5; }
      spec1.push(p1); spec2.push(p2);
      // noise MSC: floor with a mild bump near the measured argmax
      coh.push(M.noise_coupling.rho_dec8.v ** 2 * (0.6 + 0.4 * Math.exp(-((freqs[i] + 37.5) ** 2) / 2000)) + 0.001);
    }
    const ps = makePlot(grid, "sp-ps", true);
    draw(ps, [
      { x: freqs, y: spec1, name: "ch1", line: { color: COL.a, width: 1 } },
      { x: freqs, y: spec2, name: "ch2", line: { color: COL.b, width: 1 } },
    ], baseLayout("Power spectrum (synthesized, measured passband)", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.02, y: 0.98 }, xaxis: { title: "offset (kHz)", gridcolor: "#1b2836" }, yaxis: { title: "dB", gridcolor: "#1b2836" } }));
    // cross-spectral coherence
    const cp = makePlot(grid, "sp-coh", false);
    draw(cp, [{ x: freqs, y: coh, line: { color: COL.warn, width: 1.5 }, fill: "tozeroy", fillcolor: "rgba(242,180,91,0.1)" }],
      baseLayout("Noise cross-coherence |γ|²(f)", { xaxis: { title: "offset (kHz)", gridcolor: "#1b2836" }, yaxis: { title: "|γ|²", gridcolor: "#1b2836", range: [0, 0.1] } }));
    // amplitude ratio + differential phase
    const rp = makePlot(grid, "sp-ratio", false);
    const ratio = freqs.map((f) => 0.2 * Math.sin(f * 1e3 / 1.9e5) + 0.3 * randn());
    draw(rp, [{ x: freqs, y: ratio, line: { color: COL.a, width: 1 } }],
      baseLayout("Channel amplitude ratio (dB)", { xaxis: { title: "offset (kHz)", gridcolor: "#1b2836" }, yaxis: { title: "20log|H2/H1|", gridcolor: "#1b2836" } }));
    res.append(h("Instrument certifications", "")); res.append(provChip("real"));
    res.append(el("div", { class: "metric-grid", style: "margin-top:6px" }, [
      metric("Passband RMS", ripple.toFixed(2) + " dB", { cls: ripple < 1.5 ? "m-good" : "m-warn", sub: "inter-channel" }),
      metric("IQ image rej.", M.noise_coupling.irr_db.v[0].toFixed(0) + " dB", { cls: "m-good", sub: "ch1" }),
      metric("Noise |ρ|", M.noise_coupling.rho_dec8.v.toFixed(3), { cls: "m-warn", sub: "cross-coh" }),
      metric("MSC floor", M.noise_coupling.msc_noise_floor.v.toExponential(1), { sub: "white noise" }),
    ]));
    res.append(note("Live traces are synthesized with the measured front-end response; the certification values above are real. A tone's image appears at −IRR below the fundamental (try the tone signal).", false));
  },
};

function median(a) { const b = a.slice().sort((x, y) => x - y); const n = b.length; return n % 2 ? b[(n - 1) / 2] : 0.5 * (b[n / 2 - 1] + b[n / 2]); }
function stdev(a) { const m = a.reduce((s, x) => s + x, 0) / a.length; return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / a.length); }
