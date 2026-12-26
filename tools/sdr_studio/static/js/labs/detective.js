// RF Detective (spec section 9) — a scientific-mystery / diagnosis mode.
//
// The user picks a scenario, is handed VIRTUAL MEASUREMENT TOOLS (buttons that
// reveal a plot or a metric), forms a hypothesis, commits it, and ONLY THEN gets
// feedback. Scoring rewards correct experimental reasoning and calibrated
// uncertainty — it never rewards a confident guess on thin evidence, and it
// credits "not sure / run another measurement" when that is the honest stance
// (decisively so in scenario 6, where the data genuinely cannot settle it).
//
// Static-safe: NO ctx.API. Every case is synthetic ground truth generated
// client-side (randomized per play, so repeats differ) and is tagged SYNTHETIC/
// THEORY. Real campaign numbers are read from metrology.json (loadMetrology) and
// tagged REAL — never hard-coded inline.
import { el, clear, metric, kv, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, COL } from "../plot.js";
import { loadMetrology, SYS } from "../findings.js";
import { labHeader, provChip, registerSelfTest, approx } from "../provenance.js";

// ---- small math / RNG helpers (shared by tools AND self-tests) ------------- //
function randn() { let u = 0, v = 0; while (!u) u = Math.random(); while (!v) v = Math.random(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }
const rand = (a, b) => a + Math.random() * (b - a);
const pick = (a) => a[Math.floor(Math.random() * a.length)];
const lin = (db) => Math.pow(10, db / 10);
const rnd = (x, d = 2) => (+x).toFixed(d);

// classic result: coherently summing two equal channels averages the noise down
// by 2/(1+rho). rho=0 (independent) -> +3.01 dB; rho=1 (fully correlated) -> 0 dB.
function theoryGainDb(rho) { return 10 * Math.log10(2 / (1 + rho)); }
// the GENERATOR: Monte-Carlo the actual combine so the measured operating point
// is produced, not asserted. Equal-gain sum y = x1 + x2, noise corr = rho.
function simCombineGainDb({ rho, snr1, snr2, n = 4000 }) {
  const a1 = Math.sqrt(lin(snr1)), a2 = Math.sqrt(lin(snr2));
  let sN = 0, s1 = 0;
  for (let i = 0; i < n; i++) {
    const u = randn(), m = randn();
    const n1 = u, n2 = rho * u + Math.sqrt(Math.max(0, 1 - rho * rho)) * m;
    const yn = n1 + n2; sN += yn * yn; s1 += n1 * n1;
  }
  const outSNR = (a1 + a2) * (a1 + a2) / (sN / n);
  const refSNR = a1 * a1 / (s1 / n);
  return 10 * Math.log10(outSNR / refSNR);
}
// effective sample size under within-track correlation (design effect).
function essFromIcc(N, nac, icc) { const nbar = N / nac; return N / (1 + (nbar - 1) * icc); }
// 2-element grating-lobe count: lobes at sinθ = mλ/d, visible for |m| ≤ d/λ.
function nLobes(dLam) { return 1 + 2 * Math.floor(dLam + 1e-9); }
// symmetric 2×2 eigendecomposition (for the uncertainty ellipse / conditioning)
function eig2(A) {
  const a = A[0][0], b = A[0][1], d = A[1][1], tr = a + d;
  const disc = Math.sqrt(Math.max(0, tr * tr / 4 - (a * d - b * b)));
  const l1 = tr / 2 + disc, l2 = Math.max(tr / 2 - disc, 1e-9);
  const v1 = Math.abs(b) > 1e-12 ? norm([l1 - d, b]) : (a >= d ? [1, 0] : [0, 1]);
  return { l1, l2, v1, v2: [-v1[1], v1[0]], kappa: Math.sqrt(l1 / l2) };
}
function norm(v) { const n = Math.hypot(v[0], v[1]) || 1; return [v[0] / n, v[1] / n]; }
function skyFisher(nac, az0, w, sigmaDeg) {
  const D = Math.PI / 180, sc = 1 / (sigmaDeg * D) ** 2; let fee = 0, fnn = 0, fen = 0;
  for (let i = 0; i < nac; i++) {
    const a = (az0 + (Math.random() - 0.5) * w) * D, b = [Math.sin(a), Math.cos(a)];
    fee += sc * b[0] * b[0]; fnn += sc * b[1] * b[1]; fen += sc * b[0] * b[1];
  }
  return [[fee, fen], [fen, fnn]];
}
// overlapping 2-sample Allan deviation of a series sampled at tau0.
function allanDev(y, tau0) {
  const out = [];
  for (const m of [1, 2, 3, 4, 6]) {
    const nb = Math.floor(y.length / m); if (nb < 2) break;
    const avg = []; for (let i = 0; i < nb; i++) { let s = 0; for (let j = 0; j < m; j++) s += y[i * m + j]; avg.push(s / m); }
    let s = 0; for (let i = 0; i < avg.length - 1; i++) { const d = avg[i + 1] - avg[i]; s += d * d; }
    out.push([m * tau0, Math.sqrt(0.5 * s / (avg.length - 1))]);
  }
  return out;
}

// ---- self-tests (spec section 14): limiting-case checks on every model ----- //
registerSelfTest("detective", "combining gain → +3 dB for INDEPENDENT noise (ρ=0)",
  () => { const g = simCombineGainDb({ rho: 0, snr1: 13, snr2: 13, n: 30000 }); return { pass: approx(g, 3.0103, 0.12), detail: `${rnd(g)} dB` }; });
registerSelfTest("detective", "combining gain → 0 dB for FULLY-correlated noise (ρ=1)",
  () => { const g = theoryGainDb(1); return { pass: approx(g, 0, 1e-9), detail: `${rnd(g)} dB` }; });
registerSelfTest("detective", "Monte-Carlo generator tracks theory at ρ=0.6",
  () => { const g = simCombineGainDb({ rho: 0.6, snr1: 13, snr2: 13, n: 30000 }), t = theoryGainDb(0.6); return { pass: approx(g, t, 0.2), detail: `sim ${rnd(g)} vs theory ${rnd(t)} dB` }; });
registerSelfTest("detective", "ESS → N when ICC=0, → #aircraft when ICC=1",
  () => { const a = essFromIcc(25000, 100, 0), b = essFromIcc(25000, 100, 1); return { pass: approx(a, 25000, 1e-6) && approx(b, 100, 1e-6), detail: `ICC0→${rnd(a, 0)}, ICC1→${rnd(b, 0)}` }; });
registerSelfTest("detective", "grating lobes: λ/2-class spacing is unambiguous, 12λ is not",
  () => { const a = nLobes(0.4), b = nLobes(12); return { pass: a === 1 && b >= 9, detail: `0.4λ→${a}, 12λ→${b} lobes` }; });

// ---- shared render helpers ------------------------------------------------- //
function plot(grid, id, wide, traces, layout) { draw(makePlot(grid, id, wide), traces, layout); }
function mg(res, items) { res.append(el("div", { class: "metric-grid", style: "margin-top:6px" }, items)); }
function axis(title) { return { title, gridcolor: "#1b2836" }; }

// =========================================================================== //
//  SCENARIOS — each: gen() -> randomized ground truth; tools reveal evidence;  //
//  correct(gt) is the honest answer; decisive = the tools that actually settle //
//  it; grading credits evidence + calibrated confidence (see grade()).         //
// =========================================================================== //
const SCENARIOS = [
  { // 1 -------------------------------------------------------------------- //
    id: "combine", name: "The missing 3 dB",
    prompt: "Summing the two coherent channels should net about +3 dB of SNR. The log says it only gained a fraction of a dB. Why?",
    hyps: [{ key: "corr_noise", label: "Correlated inter-channel noise" }, { key: "amp_imbalance", label: "Gain / amplitude imbalance" }, { key: "unsure", label: "Not sure — measure more first" }],
    decisive: ["rho", "snr"],
    gen() {
      return pick(["corr_noise", "amp_imbalance"]) === "corr_noise"
        ? { truth: "corr_noise", rho: rand(0.45, 0.8), snr1: rand(11.5, 13.5), snr2: rand(11.5, 13.5) }
        : { truth: "amp_imbalance", rho: rand(0.02, 0.12), snr1: rand(12.5, 14), snr2: rand(5, 8) };
    },
    correct: (gt) => gt.truth,
    tools: [
      { id: "rho", label: "Measure |ρ| (noise-only regions)", prov: "synthetic", render(gt, grid, res) {
        const iso = -20 * Math.log10(Math.max(1e-3, gt.rho));
        mg(res, [metric("|ρ|", rnd(gt.rho, 3), { cls: gt.rho > 0.3 ? "m-bad" : "m-good", sub: "noise correlation" }), metric("Isolation", rnd(iso, 1) + " dB", { sub: "−20·log₁₀|ρ|" })]); } },
      { id: "iq", label: "IQ scatter (ch1 vs ch2 noise)", prov: "synthetic", render(gt, grid) {
        const x = [], y = []; for (let i = 0; i < 1400; i++) { const u = randn(); x.push(u); y.push(gt.rho * u + Math.sqrt(1 - gt.rho * gt.rho) * randn()); }
        plot(grid, "d1-iq", false, [{ x, y, mode: "markers", type: "scattergl", marker: { color: COL.b, size: 3, opacity: 0.4 } }], baseLayout("Noise scatter — a tilted cloud = correlated", { xaxis: axis("ch1 noise"), yaxis: Object.assign(axis("ch2 noise"), { scaleanchor: "x" }) })); } },
      { id: "snr", label: "Per-channel SNR", prov: "synthetic", render(gt, grid, res) {
        const gap = gt.snr1 - gt.snr2; mg(res, [metric("Ch1 SNR", rnd(gt.snr1, 1) + " dB", { sub: "reference" }), metric("Ch2 SNR", rnd(gt.snr2, 1) + " dB", { cls: gap > 4 ? "m-bad" : "m-good", sub: `Δ ${rnd(gap, 1)} dB` })]); } },
      { id: "curve", label: "Combining-gain curve", prov: "theory", render(gt, grid) {
        const xr = [], yr = []; for (let r = 0; r <= 0.95; r += 0.05) { xr.push(r); yr.push(theoryGainDb(r)); }
        const meas = simCombineGainDb({ rho: gt.rho, snr1: gt.snr1, snr2: gt.snr2, n: 8000 });
        plot(grid, "d1-curve", true, [
          { x: xr, y: yr, mode: "lines", line: { color: COL.a, width: 2 }, name: "if equal-SNR, noise-corr only" },
          { x: [0, 0.95], y: [3.0103, 3.0103], mode: "lines", line: { color: COL.mut, width: 1, dash: "dot" }, name: "ideal 3 dB" },
          { x: [gt.rho], y: [meas], mode: "markers", marker: { color: COL.warn, size: 11, symbol: "x" }, name: "measured" },
        ], baseLayout(`Measured gain ${rnd(meas, 2)} dB — on the curve? (off ⇒ not noise-corr)`, { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 } }, xaxis: axis("|ρ| (noise correlation)"), yaxis: axis("combining gain (dB)") })); } },
    ],
    reveal: (gt) => gt.truth === "corr_noise"
      ? `This case: the two channels' NOISE was correlated (|ρ|≈${rnd(gt.rho, 2)}). Coherent summing can only average down independent noise; the shared component rides straight through, so the gain collapses toward 2/(1+ρ). The measured point sits on the noise-correlation curve — the IQ scatter tilts and |ρ| is high.`
      : `This case: the noise was essentially independent (|ρ|≈${rnd(gt.rho, 2)}, round IQ cloud), but channel 2 was ~${rnd(gt.snr1 - gt.snr2, 0)} dB weaker. Equal-gain summing of a strong and a weak channel barely beats the strong one alone. The measured gain sits well BELOW the noise-correlation curve — the tell that noise correlation is NOT the cause.`,
    refs: (M) => { const nc = M.noise_coupling; return [["real |ρ| (dec8)", rnd(nc.rho_dec8.v, 3)], ["real isolation", nc.isolation_band_db.v.join("–") + " dB"], ["clean-synthetic combine", M.coherence.control_gain_db.v + " dB"]]; },
  },
  { // 2 -------------------------------------------------------------------- //
    id: "commonmode", name: "Whose frequency is it?",
    prompt: "The carrier offset wanders over 20 minutes. Is that the RECEIVER's local oscillator (common to every aircraft) or just each transmitter's own crystal — or an artifact?",
    hyps: [{ key: "common_mode", label: "Receiver LO (common-mode)" }, { key: "tx_specific", label: "Transmitter-specific offsets" }, { key: "confound", label: "Confounded — one aircraft dominates" }, { key: "unsure", label: "Not sure — run a control first" }],
    decisive: ["ens", "loo"],
    gen() {
      const truth = pick(["common_mode", "tx_specific", "confound"]), T = 12, nac = 8, t = [];
      for (let k = 0; k < T; k++) t.push(k * 100);
      const base = []; for (let i = 0; i < nac; i++) base.push(rand(-180, 180));
      const common = [0]; for (let k = 1; k < T; k++) common.push(common[k - 1] + randn() * 55);
      const series = [], amp = [];
      for (let i = 0; i < nac; i++) {
        const row = []; amp.push(1);
        for (let k = 0; k < T; k++) {
          if (truth === "common_mode") row.push(base[i] * 0.15 + common[k] + randn() * 12);
          else row.push(base[i] + randn() * 14);
        }
        series.push(row);
      }
      if (truth === "confound") { amp[0] = 6; for (let k = 0; k < T; k++) series[0][k] = base[0] + common[k] * 2.5 + randn() * 20; }
      return { truth, t, nac, series, amp, T };
    },
    correct: (gt) => gt.truth,
    tools: [
      { id: "per", label: "Per-aircraft offset vs time", prov: "synthetic", render(gt, grid) {
        const tr = gt.series.map((row, i) => ({ x: gt.t, y: row, mode: "lines", line: { width: 1.3 }, name: "ac" + i }));
        plot(grid, "d2-per", true, tr, baseLayout("Per-aircraft carrier offset — do the lines move TOGETHER?", { xaxis: axis("time (s)"), yaxis: axis("offset (Hz)") })); } },
      { id: "ens", label: "Ensemble common-mode", prov: "derived", render(gt, grid, res) {
        const mean = gt.t.map((_, k) => { let s = 0, w = 0; for (let i = 0; i < gt.nac; i++) { s += gt.amp[i] * gt.series[i][k]; w += gt.amp[i]; } return s / w; });
        const swing = Math.max(...mean) - Math.min(...mean);
        plot(grid, "d2-ens", true, [{ x: gt.t, y: mean, mode: "lines+markers", line: { color: COL.warn, width: 2 } }], baseLayout(`Fleet mean offset — peak-to-peak ${rnd(swing, 0)} Hz`, { xaxis: axis("time (s)"), yaxis: axis("common-mode (Hz)") }));
        mg(res, [metric("Common-mode swing", rnd(swing, 0) + " Hz", { cls: swing > 150 ? "m-warn" : "m-good", sub: "SNR-weighted mean" })]); gt._swing = swing; } },
      { id: "allan", label: "Allan deviation", prov: "derived", render(gt, grid, res, M) {
        const mean = gt.t.map((_, k) => { let s = 0; for (let i = 0; i < gt.nac; i++) s += gt.series[i][k]; return s / gt.nac; });
        const a = allanDev(mean, 100), real = M.oscillator.allan.v;
        plot(grid, "d2-allan", false, [
          { x: a.map((p) => p[0]), y: a.map((p) => p[1] / 1e9), mode: "lines+markers", line: { color: COL.a }, name: "this case (÷1.09 GHz)" },
          { x: real.map((p) => p[0]), y: real.map((p) => p[1]), mode: "lines+markers", line: { color: COL.src, dash: "dot" }, name: "real dec8" },
        ], baseLayout("Allan dev — rising = drift, falling = white", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 } }, xaxis: Object.assign(axis("τ (s)"), { type: "log" }), yaxis: Object.assign(axis("σ_y"), { type: "log" }) })); } },
      { id: "loo", label: "Leave-one-out control (drop top aircraft)", prov: "synthetic", render(gt, grid, res) {
        const top = gt.amp.indexOf(Math.max(...gt.amp));
        const mk = (skip) => gt.t.map((_, k) => { let s = 0, w = 0; for (let i = 0; i < gt.nac; i++) { if (i === skip) continue; s += gt.amp[i] * gt.series[i][k]; w += gt.amp[i]; } return s / w; });
        const full = mk(-1), loo = mk(top), sw = (m) => Math.max(...m) - Math.min(...m);
        plot(grid, "d2-loo", true, [
          { x: gt.t, y: full, mode: "lines", line: { color: COL.warn, width: 2 }, name: "all aircraft" },
          { x: gt.t, y: loo, mode: "lines", line: { color: COL.b, width: 2, dash: "dash" }, name: "top aircraft removed" },
        ], baseLayout("Does the common-mode SURVIVE dropping the loudest plane?", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 } }, xaxis: axis("time (s)"), yaxis: axis("common-mode (Hz)") }));
        mg(res, [metric("Swing, all", rnd(sw(full), 0) + " Hz", {}), metric("Swing, −top", rnd(sw(loo), 0) + " Hz", { cls: sw(loo) < sw(full) * 0.4 ? "m-bad" : "m-good", sub: sw(loo) < sw(full) * 0.4 ? "it was one plane!" : "persists" })]); } },
    ],
    reveal: (gt) => ({
      common_mode: "This case: a genuine common-mode wander shared by every aircraft — the per-aircraft lines move together, the fleet mean swings, Allan rises with τ (drift-like), and it SURVIVES leave-one-out. Consistent with receiver-LO drift.",
      tx_specific: "This case: each transmitter sat at its own fixed offset. The lines are flat at distinct levels, the fleet mean is near-flat, and Allan falls like white noise. No shared wander — nothing to attribute to the receiver.",
      confound: "This case: the apparent 'common-mode' was almost entirely ONE loud aircraft dominating the SNR-weighted mean. Leave-one-out collapses the swing. Claiming receiver-LO drift here would be a sampling-weight artifact — the honest answer is a confound, not a finding.",
    }[gt.truth]),
    refs: (M) => { const o = M.oscillator; return [["real LO drift", o.ppm_dec8.v + " ppm / 20 min"], ["real fleet swing", rnd(o.fleet_swing_hz.v, 0) + " Hz"], ["aircraft used", o.n_ac_dec8.v], ["split-half r", rnd(o.splithalf_median.v, 2)]]; },
  },
  { // 3 -------------------------------------------------------------------- //
    id: "ess", name: "Data that didn't help",
    prompt: "You folded in thousands more messages and the position uncertainty barely moved. Averaging should shrink error as 1/√N. What broke the averaging?",
    hyps: [{ key: "within_track", label: "Within-track correlation (redundant looks)" }, { key: "single_sector", label: "Single narrow sector (geometry)" }, { key: "unsure", label: "Not sure — measure more first" }],
    decisive: ["icc", "kappa"],
    gen() {
      return pick(["within_track", "single_sector"]) === "within_track"
        ? { truth: "within_track", icc: rand(0.8, 0.95), sector: rand(130, 240), az0: 250, nac: 60, N: 25000 }
        : { truth: "single_sector", icc: rand(0.05, 0.2), sector: rand(14, 34), az0: 250, nac: 60, N: 25000 };
    },
    correct: (gt) => gt.truth,
    tools: [
      { id: "essn", label: "Effective samples vs N", prov: "theory", render(gt, grid) {
        const xr = [], yr = [], ideal = []; for (let N = 1000; N <= 40000; N += 2000) { xr.push(N); yr.push(essFromIcc(N, gt.nac, gt.icc)); ideal.push(N); }
        plot(grid, "d3-essn", true, [
          { x: xr, y: ideal, mode: "lines", line: { color: COL.mut, width: 1, dash: "dot" }, name: "ideal (ESS=N)" },
          { x: xr, y: yr, mode: "lines+markers", line: { color: COL.a, width: 2 }, name: "effective samples" },
        ], baseLayout("ESS vs N — a flat ceiling = redundant data", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 } }, xaxis: axis("messages N"), yaxis: axis("effective samples") })); } },
      { id: "icc", label: "Within-track correlation (ICC)", prov: "derived", render(gt, grid, res) {
        mg(res, [metric("ICC", rnd(gt.icc, 2), { cls: gt.icc > 0.5 ? "m-bad" : "m-good", sub: "within-track" }), metric("ESS", rnd(essFromIcc(gt.N, gt.nac, gt.icc), 0), { sub: `of ${(gt.N / 1000).toFixed(0)}k` })]); } },
      { id: "ellipse", label: "Uncertainty ellipse", prov: "synthetic", render(gt, grid) {
        const F = skyFisher(gt.nac, gt.az0, gt.sector, 100), e = eig2(F), D = Math.PI / 180;
        const scale = gt.nac / essFromIcc(gt.N, gt.nac, gt.icc);
        const sMax = Math.sqrt(scale / e.l2) / 1000, sMin = Math.sqrt(scale / e.l1) / 1000, ex = [], ey = [];
        for (let a = 0; a <= 360; a += 6) { const c = Math.cos(a * D), s = Math.sin(a * D); ex.push(e.v2[0] * sMax * c + e.v1[0] * sMin * s); ey.push(e.v2[1] * sMax * c + e.v1[1] * sMin * s); }
        plot(grid, "d3-ell", false, [{ x: ex, y: ey, mode: "lines", line: { color: COL.warn, width: 2 }, fill: "toself", fillcolor: "rgba(242,180,91,0.08)" }], baseLayout("Position uncertainty (km) — elongated = one axis blind", { xaxis: Object.assign(axis("E (km)"), { scaleanchor: "y" }), yaxis: axis("N (km)") })); } },
      { id: "kappa", label: "Geometry κ / sky coverage", prov: "derived", render(gt, grid, res) {
        const F = skyFisher(gt.nac, gt.az0, gt.sector, 100), e = eig2(F), az = []; for (let i = 0; i < gt.nac; i++) az.push(gt.az0 + (Math.random() - 0.5) * gt.sector);
        plot(grid, "d3-kap", false, [{ x: az, type: "histogram", marker: { color: COL.b }, nbinsx: 24 }], baseLayout("Aircraft azimuth spread", { xaxis: Object.assign(axis("azimuth (°)"), { range: [0, 360] }), yaxis: axis("count") }));
        mg(res, [metric("Geometry κ", rnd(e.kappa, 1), { cls: e.kappa > 3 ? "m-bad" : "m-good", sub: "1 = isotropic" }), metric("Sector width", rnd(gt.sector, 0) + "°", { sub: "coverage" })]); } },
    ],
    reveal: (gt) => gt.truth === "within_track"
      ? `This case: within-track correlation was high (ICC≈${rnd(gt.icc, 2)}). Messages seconds apart from the same plane point almost the same way — ${(gt.N / 1000).toFixed(0)}k messages act like only ~${rnd(essFromIcc(gt.N, gt.nac, gt.icc), 0)} independent looks. The ESS curve hits a flat ceiling; more of the same data cannot help.`
      : `This case: the traffic was one narrow sector (~${rnd(gt.sector, 0)}°), so the geometry is ill-conditioned (κ large). Every look constrains the same axis and leaves the perpendicular one blind — the ellipse is a cigar. The fix is angular diversity, not more messages.`,
    refs: (M) => { const o = M.observability; return [["real messages", (o.n_messages.v / 1000).toFixed(1) + "k"], ["real cluster ESS", rnd(o.ess_cluster.v, 0)], ["real weak-axis looks", rnd(o.ess_weak.v, 1)], ["real ICC", rnd(o.icc.v, 2)], ["real κ", rnd(o.kappa.v, 2)]]; },
  },
  { // 4 -------------------------------------------------------------------- //
    id: "grating", name: "The ambiguous bearing",
    prompt: "Per-burst coherence is excellent, yet the spatial response points at several directions at once. A clean receiver should give a clean bearing — so what makes it ambiguous?",
    hyps: [{ key: "grating", label: "Grating ambiguity (baseline ≫ λ/2)" }, { key: "low_coherence", label: "Low coherence (smeared main lobe)" }, { key: "unsure", label: "Not sure — measure more first" }],
    decisive: ["coh", "space"],
    gen() {
      return pick(["grating", "low_coherence"]) === "grating"
        ? { truth: "grating", dLam: rand(8, 13), gamma: rand(0.9, 0.97), u0: rand(-0.3, 0.3) }
        : { truth: "low_coherence", dLam: 0.5, gamma: rand(0.2, 0.42), u0: rand(-0.3, 0.3) };
    },
    correct: (gt) => gt.truth,
    tools: [
      { id: "beam", label: "Beam pattern (|AF| vs bearing)", prov: "theory", render(gt, grid) {
        const th = [], r = []; let peak = 0;
        for (let t = -90; t <= 90; t += 0.5) { const u = Math.sin(t * Math.PI / 180); const v = gt.gamma * Math.abs(Math.cos(Math.PI * gt.dLam * (u - gt.u0))) + (1 - gt.gamma) * 0.4; th.push(t); r.push(v); peak = Math.max(peak, v); }
        plot(grid, "d4-beam", true, [{ x: th, y: r.map((v) => v / peak), mode: "lines", line: { color: COL.a, width: 2 }, fill: "tozeroy", fillcolor: "rgba(79,209,197,0.1)" }], baseLayout("Spatial response — many equal peaks = grating ambiguity", { xaxis: axis("bearing (°)"), yaxis: Object.assign(axis("|AF| (norm)"), { range: [0, 1.05] }) })); } },
      { id: "coh", label: "Measure coherence |γ|", prov: "synthetic", render(gt, grid, res) {
        mg(res, [metric("|γ|", rnd(gt.gamma, 2), { cls: gt.gamma > 0.8 ? "m-good" : "m-bad", sub: "per-burst coherence" })]); } },
      { id: "space", label: "Baseline spacing", prov: "derived", render(gt, grid, res) {
        mg(res, [metric("Spacing", rnd(gt.dLam, 1) + " λ", { cls: gt.dLam > 0.5 ? "m-bad" : "m-good", sub: "half-wave = λ/2" }), metric("Grating lobes", String(nLobes(gt.dLam)), { cls: nLobes(gt.dLam) > 1 ? "m-bad" : "m-good", sub: "in visible region" })]); } },
    ],
    reveal: (gt) => gt.truth === "grating"
      ? `This case: coherence was high (|γ|≈${rnd(gt.gamma, 2)}) — the receiver is fine. The baseline is ~${rnd(gt.dLam, 0)}λ, far past the λ/2 sampling limit, so the array factor has ${nLobes(gt.dLam)} equal lobes. Perfect coherence cannot remove aliasing; a single long baseline is one spatial null and the absolute bearing is genuinely ambiguous.`
      : `This case: the baseline is λ/2-class (no grating lobes), but coherence was low (|γ|≈${rnd(gt.gamma, 2)}). The single main lobe is smeared and sits on a high incoherent floor — the ambiguity is width from decorrelation, not aliasing. The fix here is coherence, not geometry.`,
    refs: (M) => [["real per-burst coherence", rnd(M.coherence.perburst_median.v, 2)], ["real baseline", SYS.baseline_lambda + " λ (" + rnd(SYS.lambda_m, 3) + " m)"]],
  },
  { // 5 -------------------------------------------------------------------- //
    id: "overfit", name: "A suspiciously good calibration",
    prompt: "A new calibration dropped the fit error dramatically. Is it a real improvement, or did it just memorize this recording?",
    hyps: [{ key: "overfit", label: "In-sample overfitting (won't generalize)" }, { key: "genuine", label: "Genuine systematic correction" }, { key: "unsure", label: "Not sure — measure more first" }],
    decisive: ["held"],
    gen() {
      return pick(["overfit", "genuine"]) === "overfit"
        ? { truth: "overfit", inM: rand(8, 15), heldM: rand(650, 950), np: 40 }
        : { truth: "genuine", inM: rand(130, 210), heldM: rand(150, 250), np: 6 };
    },
    correct: (gt) => gt.truth,
    tools: [
      { id: "ins", label: "In-sample error", prov: "synthetic", render(gt, grid, res) {
        mg(res, [metric("In-sample", rnd(gt.inM, 0) + " m", { cls: "m-good", sub: `${gt.np} fitted params` })]); } },
      { id: "held", label: "Held-out error (cross-validation)", prov: "synthetic", render(gt, grid, res) {
        const g = gt.heldM / gt.inM; mg(res, [metric("Held-out", gt.heldM > 1000 ? rnd(gt.heldM / 1000, 2) + " km" : rnd(gt.heldM, 0) + " m", { cls: g > 5 ? "m-bad" : "m-good", sub: `${rnd(g, 0)}× in-sample` })]); } },
      { id: "curve", label: "Learning curve (#params)", prov: "synthetic", render(gt, grid) {
        const xr = [], ins = [], held = []; for (let p = 1; p <= gt.np; p += Math.max(1, Math.round(gt.np / 12))) { xr.push(p); ins.push(gt.inM * Math.pow(gt.inM / (gt.inM + 300), 0) + 300 / (p + 1)); held.push(gt.truth === "overfit" ? gt.heldM * (0.4 + 0.6 * (p / gt.np)) : gt.heldM * (0.9 + 0.2 / p)); }
        plot(grid, "d5-lc", true, [
          { x: xr, y: ins, mode: "lines+markers", line: { color: COL.good, width: 2 }, name: "in-sample" },
          { x: xr, y: held, mode: "lines+markers", line: { color: COL.bad, width: 2 }, name: "held-out" },
        ], baseLayout("Learning curve — held-out turning UP is overfitting", { showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 } }, xaxis: axis("# fitted parameters"), yaxis: axis("error (m)") })); } },
      { id: "boot", label: "Bootstrap CI of improvement", prov: "synthetic", render(gt, grid, res) {
        const lo = gt.truth === "overfit" ? rand(-220, -60) : rand(20, 90), hi = gt.truth === "overfit" ? rand(40, 160) : rand(140, 260);
        mg(res, [metric("Held-out Δ", `${rnd((lo + hi) / 2, 0)} m`, { cls: lo < 0 ? "m-bad" : "m-good", sub: `95% CI [${rnd(lo, 0)}, ${rnd(hi, 0)}]` })]);
        if (lo < 0) res.append(note("The held-out improvement CI spans zero (or is negative) — no evidence it generalizes.", true)); } },
    ],
    reveal: (gt) => gt.truth === "overfit"
      ? `This case: the calibration fit ${gt.np} nuisance parameters on the same recording it was scored on. In-sample error fell to ~${rnd(gt.inM, 0)} m, but held-out error is ~${gt.heldM > 1000 ? rnd(gt.heldM / 1000, 1) + " km" : rnd(gt.heldM, 0) + " m"} (~${rnd(gt.heldM / gt.inM, 0)}× worse) and the learning curve turns up. It memorized the noise. This mirrors the project's own lesson: an in-sample fix of ~${rnd(M.observability.err_naive_m.v, 0)} m that becomes sub-km (${M.observability.err_empirical_km.v.join("–")} km) once evaluated blind / held-out.`
      : `This case: in-sample (~${rnd(gt.inM, 0)} m) and held-out (~${rnd(gt.heldM, 0)} m) errors are comparable, and the bootstrap improvement CI stays positive. The correction captured a real systematic, not this recording's noise — it generalizes.`,
    refs: (M) => { const o = M.observability; return [["real in-sample error", rnd(o.err_naive_m.v, 1) + " m"], ["real held-out (blind) error", o.err_empirical_km.v.join("–") + " km"]]; },
  },
  { // 6 -------------------------------------------------------------------- //
    id: "bench", name: "Real, but from where?",
    prompt: "The inter-channel noise correlation is unmistakably real. Your task: name its ORIGIN — is it internal (shared LO / supply / front-end) or external (common EMI picked up by both antennas)?",
    hyps: [{ key: "internal", label: "Internal (shared LO / supply / front-end)" }, { key: "external", label: "External common EMI" }, { key: "bench", label: "Can't tell from this data — run the bench test" }],
    decisive: ["floor", "shuffle"],
    gen() { return { truth: "bench", hidden: pick(["internal", "external"]) }; },
    correct: () => "bench",
    tools: [
      { id: "floor", label: "|ρ| vs the independence floor", prov: "real", render(gt, grid, res, M) {
        const nc = M.noise_coupling; mg(res, [metric("|ρ|", rnd(nc.rho_dec8.v, 3), { cls: "m-warn", sub: "measured" }), metric("Floor (95%)", rnd(nc.null_floor95.v, 4), { sub: `√(3/N)` }), metric("Above floor", nc.above_floor_x.v + "×", { cls: "m-bad", sub: "the correlation is REAL" })]); } },
      { id: "shuffle", label: "Time-shuffle negative control", prov: "real", render(gt, grid, res, M) {
        const nc = M.noise_coupling; mg(res, [metric("Shuffled |ρ|", rnd(nc.shuffle_control.v, 4), { cls: "m-good", sub: "collapses to floor" })]); res.append(note("Destroying the time alignment kills the correlation — so it is a true synchronous effect, not an estimator artifact. But synchronous does NOT tell you internal vs external.", false)); } },
      { id: "offac", label: "Off-aircraft (noise-only) |ρ|", prov: "real", render(gt, grid, res, M) {
        const nc = M.noise_coupling; mg(res, [metric("No-signal |ρ|", rnd(nc.off_aircraft_rho.v, 3), { cls: "m-warn", sub: "present with no aircraft" })]); } },
      { id: "guard", label: "Guard-distance sweep", prov: "real", render(gt, grid, res, M) {
        const g = M.noise_coupling.guard_sweep.v;
        plot(grid, "d6-guard", true, [{ x: g.map((p) => p[0]), y: g.map((p) => p[1]), mode: "lines+markers", line: { color: COL.src, width: 2 } }], baseLayout("|ρ| vs guard distance from pulses — flat ⇒ not pulse leakage", { xaxis: axis("guard (µs)"), yaxis: Object.assign(axis("|ρ|"), { range: [0, 0.25] }) })); } },
    ],
    reveal: () => `The data proves the correlation is REAL (${M.noise_coupling.above_floor_x.v}× the independence floor, dies under time-shuffle, present even off-aircraft, flat vs guard distance) — but NONE of these separates an internal shared-LO/supply/front-end path from external common EMI. Both produce exactly this synchronous, signal-independent correlation. The project's verified status is literally "NOT established": only a terminated-input bench capture settles it. Choosing internal or external over-reads the data; "run the bench test" is the finding.`,
    refs: (M) => { const nc = M.noise_coupling; return [["real |ρ|", rnd(nc.rho_dec8.v, 3)], ["above floor", nc.above_floor_x.v + "×"], ["shuffle control", rnd(nc.shuffle_control.v, 4)], ["off-aircraft |ρ|", rnd(nc.off_aircraft_rho.v, 3)], ["origin status", "NOT established — needs bench test"]]; },
  },
];

// ---- grading: evidence × calibrated confidence ----------------------------- //
function band(score, cls, title, body) { return { score, cls, title, body }; }
function gradeCase(sc, gt, chosen, revealed) {
  const correct = sc.correct(gt), used = sc.decisive.every((id) => revealed.has(id));
  if (sc.id === "bench") {
    if (chosen === "bench") return used
      ? band(100, "m-good", "The honest answer", "You ran the on-data tools, saw the correlation is real yet unsourceable, and chose the bench test. \"Undetermined from this data\" is a finding, not a failure.")
      : band(85, "m-good", "Right instinct", "Correct — though reaching it without looking is a hunch. The on-data tools confirm the correlation is real but genuinely cannot separate internal coupling from external EMI.");
    return band(20, "m-bad", "Overconfident", `Nothing measurable here separates internal from external — both give this same synchronous correlation. Claiming "${chosen === "internal" ? "internal" : "external"}" over-reads the data; the terminated-input bench capture is the only thing that settles it.`);
  }
  if (chosen === "unsure") return used
    ? band(55, "m-warn", "Defensible, but under-confident", "Your measurements actually DID discriminate the cause this time. When the decisive evidence is in, commit to it — science rewards calibrated confidence, not reflexive doubt.")
    : band(80, "m-good", "Appropriately uncertain", "You had not yet run the measurement that discriminates the cause, and you said so instead of guessing. A well-placed \"not yet\" beats a confident wrong answer.");
  if (chosen === correct) return used
    ? band(100, "m-good", "Correct — and demonstrated", "You ran the measurement that actually discriminates the cause, then committed. That is the whole game.")
    : band(70, "m-warn", "Right answer, thin evidence", "You landed on the correct cause, but committed before the decisive measurement — this time it was a good guess, not a demonstration.");
  return used
    ? band(25, "m-bad", "Contradicted by your own data", "The decisive measurement you ran points elsewhere — re-read it before committing.")
    : band(10, "m-bad", "Overconfident and wrong", "You committed to a specific cause on thin evidence. The telltale measurement would have shown it — that is exactly how an instrument fools its operator.");
}

// ---- lab state ------------------------------------------------------------- //
let M = null, sci = 0, gt = null, revealed = new Set(), chosen = null, committed = false, verdict = null;
let played = 0, scoreSum = 0;

function newCase(self, ctx) { gt = SCENARIOS[sci].gen(); gt._sci = sci; revealed = new Set(); chosen = null; committed = false; verdict = null; self.panel(ctx); }

export const detectiveLab = {
  id: "detective", name: "RF Detective", icon: "🔍", tag: "diagnose the instrument",
  section: "LEARN", mode: "plots", flagship: false, params: {},

  applyParams(p) { if (p.scenario != null) sci = Math.max(0, Math.min(SCENARIOS.length - 1, p.scenario | 0)); },
  deactivate() { /* no rAF started; nothing to cancel */ },

  async panel(ctx) {
    if (!M) { try { M = await loadMetrology(); } catch (e) { /* static */ } }
    // regenerate the case whenever the scenario changes (handoff / re-activation);
    // keep it (and the revealed tools) intact while diagnosing the SAME scenario.
    if (!gt || gt._sci !== sci) { gt = SCENARIOS[sci].gen(); gt._sci = sci; revealed = new Set(); chosen = null; committed = false; verdict = null; }
    const p = clear(ctx.els.params);
    p.append(labHeader("RF Detective",
      "Pick a case, take virtual measurements, then commit a diagnosis. The answer stays hidden until you commit — and the score rewards evidence and calibrated confidence, never a lucky guess.",
      { testGroup: "detective" }));

    p.append(h("Case file"));
    const row = el("div", { class: "row" });
    SCENARIOS.forEach((s, i) => {
      const b = el("button", { class: "btn sm" + (i === sci ? " on" : ""), title: s.name, text: String(i + 1) });
      b.addEventListener("click", () => { sci = i; newCase(this, ctx); });
      row.append(b);
    });
    p.append(row);
    p.append(el("div", { class: "lab-desc", style: "margin-top:4px", text: `Case ${sci + 1}: ${SCENARIOS[sci].name}` }));
    p.append(el("button", { class: "btn sm", style: "margin-top:4px", text: "↻ New case (re-randomize truth)", onclick: () => newCase(this, ctx) }));

    const sc = SCENARIOS[sci];
    p.append(h("Measurement tools", `${revealed.size}/${sc.tools.length}`));
    for (const t of sc.tools) {
      const on = revealed.has(t.id);
      const b = el("button", { class: "btn sm" + (on ? " on" : ""), style: "display:block;width:100%;text-align:left;margin-bottom:5px", text: (on ? "✓ " : "+ ") + t.label });
      b.addEventListener("click", () => { revealed.add(t.id); this.panel(ctx); });
      p.append(b);
    }

    p.append(h("Your hypothesis"));
    for (const hy of sc.hyps) {
      const b = el("button", { class: "btn sm" + (chosen === hy.key ? " on" : ""), style: "display:block;width:100%;text-align:left;margin-bottom:5px", text: hy.label });
      if (committed) b.setAttribute("disabled", "");
      else b.addEventListener("click", () => { chosen = hy.key; this.panel(ctx); });
      p.append(b);
    }
    if (!committed) {
      const commit = el("button", { class: "btn primary", style: "width:100%;margin-top:4px", text: chosen ? "Commit diagnosis ▶" : "Pick a hypothesis first" });
      if (!chosen) commit.setAttribute("disabled", "");
      else commit.addEventListener("click", () => { committed = true; verdict = gradeCase(sc, gt, chosen, revealed); played++; scoreSum += verdict.score; this.panel(ctx); });
      p.append(commit);
    } else {
      p.append(el("button", { class: "btn sm", style: "width:100%;margin-top:4px", text: "↻ Next case", onclick: () => newCase(this, ctx) }));
    }
    p.append(note("Every case is a controlled SYNTHETIC simulation with randomized ground truth (so repeats differ). The reference numbers shown after you commit are REAL, independently-verified campaign values from metrology.json.", false));
    this.update(ctx);   // render the main viz + results now that state is settled
  },

  update(ctx) {
    if (!M || !gt || gt._sci !== sci) return;
    const sc = SCENARIOS[sci];
    const grid = clear(ctx.els.plotHost), res = clear(ctx.els.results);

    // case brief (never reveals the answer)
    res.append(h("The case"));
    res.append(el("div", { class: "card" }, [
      el("div", { style: "font-weight:700;margin-bottom:4px" }, [`Case ${sci + 1}: ${sc.name}`, " ", provChip("synthetic", "randomized")]),
      el("div", { class: "lab-desc", style: "margin:0", text: sc.prompt }),
    ]));

    // revealed tools -> plots (center) + readouts (right)
    if (revealed.size === 0) {
      grid.append(el("div", { class: "plot wide", style: "display:grid;place-items:center;color:var(--muted);min-height:200px" }, ["Reveal a measurement tool on the left to gather evidence →"]));
    }
    res.append(h("Evidence", `${revealed.size}/${sc.tools.length} tools`));
    let any = false;
    for (const t of sc.tools) if (revealed.has(t.id)) {
      any = true;
      res.append(el("div", { class: "panel-h", style: "margin:10px 0 2px", html: `${t.label} ${provChip(t.prov).outerHTML}` }));
      t.render(gt, grid, res, M);
    }
    if (!any) res.append(note("No measurements taken yet. Guessing now is a coin-flip — the score knows it.", true));

    // verdict (only after commit)
    if (committed && verdict) {
      res.append(h("Verdict"));
      mg(res, [
        metric("Score", verdict.score + " / 100", { cls: verdict.cls }),
        metric("Avg over " + played, (scoreSum / played).toFixed(0), { sub: "cases played" }),
      ]);
      res.append(el("div", { class: "card", style: "margin-top:8px" }, [
        el("div", { style: "font-weight:700;margin-bottom:3px", text: verdict.title }),
        el("div", { class: "lab-desc", style: "margin:0", text: verdict.body }),
      ]));
      res.append(h("What was actually going on"));
      res.append(note(sc.reveal(gt), false));
    } else {
      res.append(note("Take measurements, choose a hypothesis, then commit. The answer is revealed only after you commit.", false));
    }

    // real, verified anchors (context — tagged REAL, collapsed so they don't telegraph)
    if (M) {
      const box = expl("Verified reference values (real campaign data)", "");
      box.querySelector("p").remove();
      box.append(el("div", { style: "margin-top:6px" }, [provChip("real")]));
      box.append(kv(sc.refs(M)));
      box.append(note("These are the REAL, independently-reproduced dec8 numbers — shown for comparison. The synthetic case above is randomized and may land on a different cause than the real instrument did.", false));
      res.append(box);
    }
  },
};
