// phasorlab/signalphys.js — "two-channel signal microphysics" computation engine.
//
// PURE ES module: no three/DOM/fetch, no Date.now()/Math.random()/argless
// new Date(). All stochastic behaviour flows from a seeded PRNG passed in as an
// argument, so every output is bit-for-bit reproducible in a headless harness.
//
// ----------------------------------------------------------------------------
// WHAT IS WHAT (read before trusting any number this file emits)
// ----------------------------------------------------------------------------
// SYNTHETIC / ILLUSTRATIVE (a teaching generator, NOT captured data):
//   * adsbEnvelope()  — a hand-built PPM power envelope for a 1090 MHz ADS-B
//     extended squitter (8 us preamble + 112 us data, 0.5 us half-chips). We
//     synthesize it to SHOW what a burst looks like; it is not a recording.
//   * twoChannelIQ()  — a two-coherent-channel IQ generator (common signal +
//     per-channel + correlated noise, with amplitude imbalance, phase offset,
//     integer sample delay, CFO and phase jitter). A didactic model, not a
//     measured waveform.
//
// THEORY / CLOSED FORM (exact, derived, not simulated):
//   * combiningGainDb() — the maximal-ratio / whitened-matched-filter output
//     SNR gain of coherent two-channel combining, RELATIVE to the best single
//     channel, as a closed-form function of the inter-channel NOISE correlation.
//     This is the honest explanation of why shared (correlated) noise caps the
//     combining gain. See the derivation in the function's comment.
//   * covariance / coherence / eig2x2Hermitian — standard estimators / linear
//     algebra on the 2x2 Hermitian sample covariance.
//
// REAL MEASURED REFERENCE VALUES (from actual recordings; hard-coded here ONLY
// as labelled reference constants, never produced by the synthetic model):
//   * Inter-channel NOISE correlation magnitude |rho_n| ~= 0.184 (recording A)
//     and ~= 0.134 (recording B). This "noise coupling" is the key finding: the
//     two channels share noise, which caps coherent-combining gain.
//   * Signal COHERENCE: median ~= 0.96, ceiling ~= 0.987 (deficit ~= 0.013).
// These are exposed as REFERENCE (below) for labs to plot alongside the model.
//
// Physical constants used throughout (do not invent others):
//   carrier f_c = 1090 MHz, wavelength lambda = 0.2750 m, sample rate fs = 2.4 MS/s.
// ----------------------------------------------------------------------------

const DEG = Math.PI / 180;

// Measured reference constants (labelled DATA — not outputs of the model).
export const REFERENCE = Object.freeze({
  fcHz: 1090e6,
  lambdaM: 0.2750,
  fsDefault: 2.4e6,
  noiseCorrMag: Object.freeze({ recordingA: 0.184, recordingB: 0.134 }),
  signalCoherence: Object.freeze({ median: 0.96, ceiling: 0.987, deficit: 0.013 }),
});

// ============================================================================
// 1. Complex helpers  (representation: {re, im} objects, used consistently)
// ============================================================================
export function cAdd(a, b) { return { re: a.re + b.re, im: a.im + b.im }; }
export function cMul(a, b) { return { re: a.re * b.re - a.im * b.im, im: a.re * b.im + a.im * b.re }; }
export function cConj(a) { return { re: a.re, im: -a.im }; }
export function cAbs(a) { return Math.hypot(a.re, a.im); }
export function cScale(a, s) { return { re: a.re * s, im: a.im * s }; }
// module-local convenience
const C = (re = 0, im = 0) => ({ re, im });
const cExp = (theta) => ({ re: Math.cos(theta), im: Math.sin(theta) }); // unit phasor e^{j theta}

// ============================================================================
// 2. Seeded PRNG (mulberry32) — deterministic ()=>[0,1)
// ============================================================================
export function rng(seed) {
  // Coerce to a 32-bit unsigned integer state.
  let a = (seed >>> 0);
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ============================================================================
// 3. gaussian2 — one standard normal N(0,1) via Box–Muller from a given prng
// ============================================================================
export function gaussian2(prng) {
  let u1 = prng();
  // guard log(0): the half-open [0,1) PRNG can return exactly 0.
  if (u1 <= 0) u1 = Number.MIN_VALUE;
  const u2 = prng();
  const r = Math.sqrt(-2 * Math.log(u1));
  return r * Math.cos(2 * Math.PI * u2); // return one normal; the sin() twin is discarded
}

// ============================================================================
// 4. adsbEnvelope — SYNTHETIC PPM power envelope (preamble + a few data chips)
// ============================================================================
// Mode-S / ADS-B extended-squitter structure (illustrative):
//   Preamble: four 0.5-us pulses beginning at t = 0, 1.0, 3.5, 4.5 us.
//   Data: 1 Mbit/s PPM. Each bit occupies 1.0 us = two 0.5-us half-chips.
//     bit 1 -> energy in the FIRST half-chip; bit 0 -> energy in the SECOND.
// Output: a Float array of the power envelope (peak-normalized to 1) sampled at
// fs. If nSamples is omitted, enough samples to cover the whole burst are used.
const DEFAULT_MSG_BITS = [ // fixed illustrative pattern (first bytes of a DF17-style frame: 0x8D 0x4B 0x1A)
  1, 0, 0, 0, 1, 1, 0, 1,
  0, 1, 0, 0, 1, 0, 1, 1,
  0, 0, 0, 1, 1, 0, 1, 0,
];
export function adsbEnvelope(nSamples, { fs = 2.4e6, msgBits = DEFAULT_MSG_BITS } = {}) {
  const PRE = [0.0, 1.0, 3.5, 4.5]; // preamble pulse starts, microseconds
  const HALF = 0.5;                 // half-chip width, microseconds
  const dataStartUs = 8.0;          // data begins after the 8-us preamble window
  const burstUs = dataStartUs + msgBits.length * 1.0;
  const n = Number.isFinite(nSamples) && nSamples > 0
    ? Math.floor(nSamples)
    : Math.ceil(burstUs * 1e-6 * fs) + 4;
  const env = new Float64Array(n);
  const inPulse = (tUs, startUs) => (tUs >= startUs && tUs < startUs + HALF) ? 1 : 0;
  let peak = 0;
  for (let k = 0; k < n; k++) {
    const tUs = (k / fs) * 1e6; // sample time in microseconds
    let p = 0;
    for (let i = 0; i < PRE.length; i++) p += inPulse(tUs, PRE[i]);
    for (let b = 0; b < msgBits.length; b++) {
      const bitStart = dataStartUs + b * 1.0;
      const pulseStart = msgBits[b] ? bitStart : bitStart + HALF;
      p += inPulse(tUs, pulseStart);
    }
    if (p > 1) p = 1; // overlapping specifications never exceed unit power here
    env[k] = p;
    if (p > peak) peak = p;
  }
  if (peak > 0) for (let k = 0; k < n; k++) env[k] /= peak; // normalize to peak 1
  return env;
}

// ============================================================================
// 5. twoChannelIQ — SYNTHETIC two-coherent-channel IQ generator
// ============================================================================
// A common complex signal s[k] arrives on both channels:
//   x1[k] = s[k] + n1[k]
//   x2[k] = a2 * e^{j dPhi} * s[k - delay] * e^{j 2pi cfo k/fs} * e^{j jitter[k]} + n2[k]
// with
//   a2 = 10^(ampImbalanceDb/20),  dPhi = dPhiDeg * pi/180,
//   jitter[k] ~ N(0, (phaseJitterDeg*pi/180)^2)  [std = phaseJitterDeg degrees],
//   s[k] = unit-amplitude slow tone e^{j 2pi f0 k/fs}, f0 = 1 kHz (teaching default).
// Noise: complex Gaussian, per-channel power sigma^2 = 10^(-snrDb/10) (signal
// power is 1, so snrDb is the per-channel signal-to-noise ratio). Correlated
// across channels by construction:
//   n2 = noiseCorr * n1 + sqrt(1 - noiseCorr^2) * n_indep
// which gives corr(n1, n2) = noiseCorr while keeping Var(n2) = Var(n1) = sigma^2.
// NOTE: sampleDelay is an INTEGER sample shift (s[k-delay] = 0 for k < delay);
//       sub-sample / fractional delay is intentionally NOT modeled here.
// Everything is deterministic from `seed`.
export function twoChannelIQ({
  n = 2048, snrDb = 10, dPhiDeg = 0, ampImbalanceDb = 0, noiseCorr = 0,
  sampleDelay = 0, cfoHz = 0, phaseJitterDeg = 0, fs = 2.4e6, f0Hz = 1000, seed = 1,
} = {}) {
  const prng = rng(seed);
  const a2 = Math.pow(10, ampImbalanceDb / 20);
  const dPhi = dPhiDeg * DEG;
  const jitterStd = phaseJitterDeg * DEG;      // radians
  const sigma2 = Math.pow(10, -snrDb / 10);    // per-channel noise power
  const sigma = Math.sqrt(sigma2);
  const nCorr = Math.max(0, Math.min(1, noiseCorr));
  const kIndep = Math.sqrt(Math.max(0, 1 - nCorr * nCorr));
  const delay = Math.round(sampleDelay);
  const nScale = sigma / Math.SQRT2;           // so E[|n|^2] = sigma^2 for complex n

  const s = (k) => cExp(2 * Math.PI * f0Hz * k / fs); // common unit-amplitude tone

  const x1 = new Array(n), x2 = new Array(n);
  for (let k = 0; k < n; k++) {
    // Draw noise in a FIXED order so the stream is reproducible from the seed.
    const n1 = C(gaussian2(prng) * nScale, gaussian2(prng) * nScale);
    const ni = C(gaussian2(prng) * nScale, gaussian2(prng) * nScale);
    const n2 = cAdd(cScale(n1, nCorr), cScale(ni, kIndep)); // corr(n1,n2)=noiseCorr
    const jit = jitterStd > 0 ? gaussian2(prng) * jitterStd : 0;

    // Channel 1: common signal + n1.
    x1[k] = cAdd(s(k), n1);

    // Channel 2: delayed, imbalanced, phase-offset, CFO-rotated, jittered signal + n2.
    const kd = k - delay;
    let sig2 = C(0, 0);
    if (kd >= 0) {
      const rot = dPhi + 2 * Math.PI * cfoHz * k / fs + jit;
      sig2 = cScale(cMul(s(kd), cExp(rot)), a2);
    }
    x2[k] = cAdd(sig2, n2);
  }

  return {
    x1, x2,
    truth: {
      n, snrDb, dPhiDeg, dPhiRad: dPhi, ampImbalanceDb, a2, noiseCorr: nCorr,
      sampleDelay: delay, cfoHz, phaseJitterDeg, phaseJitterRad: jitterStd,
      fs, f0Hz, sigma2, seed,
    },
  };
}

// ============================================================================
// 6. covariance — 2x2 complex sample covariance R = (1/N) sum x x^H
// ============================================================================
// x = [x1[k], x2[k]]^T. R11,R22 are real >= 0; R21 = conj(R12). Returned both
// as named fields and as a plain nested-array form `M` = [[R11c,R12],[R21,R22c]].
export function covariance(x1, x2) {
  const N = Math.min(x1.length, x2.length);
  let r11 = 0, r22 = 0, r12re = 0, r12im = 0;
  for (let k = 0; k < N; k++) {
    const a = x1[k], b = x2[k];
    r11 += a.re * a.re + a.im * a.im;          // |x1|^2
    r22 += b.re * b.re + b.im * b.im;          // |x2|^2
    // x1 * conj(x2)
    r12re += a.re * b.re + a.im * b.im;
    r12im += a.im * b.re - a.re * b.im;
  }
  const inv = N > 0 ? 1 / N : 0;
  const R11 = r11 * inv, R22 = r22 * inv;
  const R12 = C(r12re * inv, r12im * inv);
  const R21 = cConj(R12);                      // Hermitian by construction
  return {
    R11, R22, R12, R21,
    M: [[C(R11, 0), R12], [R21, C(R22, 0)]],
  };
}

// ============================================================================
// 7. coherence — |R12| / sqrt(R11 R22), in [0,1]
// ============================================================================
export function coherence(x1, x2) {
  const { R11, R22, R12 } = covariance(x1, x2);
  const den = Math.sqrt(R11 * R22);
  if (den <= 0) return 0;
  return cAbs(R12) / den;
}

// ============================================================================
// 8. eig2x2Hermitian — closed-form eigen-decomposition of a 2x2 Hermitian R
// ============================================================================
// R = [[R11, R12], [conj(R12), R22]], R11,R22 real. Eigenvalues are real,
// lambda1 >= lambda2 >= 0 for a PSD covariance. Eigenvectors are complex,
// unit-norm. Uses lambda = (tr +/- sqrt(tr^2 - 4 det)) / 2, det = R11 R22 - |R12|^2,
// discriminant = (R11-R22)^2 + 4|R12|^2 >= 0 (always real).
export function eig2x2Hermitian(R) {
  const R11 = R.R11, R22 = R.R22, R12 = R.R12;
  const mag2 = R12.re * R12.re + R12.im * R12.im; // |R12|^2
  const tr = R11 + R22;
  const det = R11 * R22 - mag2;
  const disc = Math.sqrt(Math.max(0, (R11 - R22) * (R11 - R22) + 4 * mag2));
  let lambda1 = (tr + disc) / 2;
  let lambda2 = (tr - disc) / 2;
  if (lambda2 < 0 && lambda2 > -1e-12) lambda2 = 0; // clamp tiny negative round-off

  // Eigenvector for eigenvalue L: v = [R12, L - R11] (valid when |R12| > 0).
  // When R12 ~ 0 the matrix is diagonal, eigenvectors are the standard basis.
  const vecFor = (L, pickFirstBasis) => {
    if (mag2 > 1e-30) {
      const v = [C(R12.re, R12.im), C(L - R11, 0)];
      const nrm = Math.hypot(cAbs(v[0]), cAbs(v[1])) || 1;
      return [cScale(v[0], 1 / nrm), cScale(v[1], 1 / nrm)];
    }
    return pickFirstBasis ? [C(1, 0), C(0, 0)] : [C(0, 0), C(1, 0)];
  };

  // For the diagonal case, associate the larger eigenvalue with the larger diagonal.
  const firstIsE1 = R11 >= R22;
  const v1 = vecFor(lambda1, firstIsE1);
  const v2 = vecFor(lambda2, !firstIsE1);
  return { lambda1, lambda2, v1, v2 };
}

// ============================================================================
// 9. combiningGainDb — THEORY: coherent-combining SNR gain vs. best single chan
// ============================================================================
// Signal model: received vector x = h s + n, with signal power P_s, channel
// vector h = [1, a2] (a2 = amplitude imbalance), and noise covariance
//   R_n = sigma^2 * [[1, rho], [rho, 1]]          (rho = inter-channel NOISE corr)
// (equal per-channel noise power sigma^2, correlation rho taken real in-phase).
//
// The maximum-SNR (whitened matched-filter / MVDR) combiner weight is
//   w ∝ R_n^{-1} h,   output SNR = P_s * h^H R_n^{-1} h.
// Single-channel i SNR = P_s |h_i|^2 / sigma^2. The best single channel has
//   SNR_best = P_s * max(1, a2^2) / sigma^2.
// With R_n^{-1} = (1/(sigma^2 (1-rho^2))) [[1,-rho],[-rho,1]],
//   h^H R_n^{-1} h = (1 - 2 rho a2 + a2^2) / (sigma^2 (1 - rho^2)).
// GAIN (linear) relative to the best single channel (sigma^2 and P_s cancel):
//   G(rho, a2) = (1 - 2 rho a2 + a2^2) / ((1 - rho^2) * max(1, a2^2))
// Note G is independent of snrDb for LINEAR combining (the snrDb argument is
// kept for API/context; it does not change the gain).
//
// Equal-power limit (a2 = 1, the headline case):
//   G(rho) = (2 - 2 rho) / (1 - rho^2) = 2 / (1 + rho)
//     rho = 0  -> G = 2   -> +3.0103 dB   (independent noise: full +3 dB MRC gain)
//     rho = 1  -> G = 1   ->  0 dB         (fully correlated noise: no gain over one channel)
// The ~0.18 measured noise correlation therefore caps the achievable gain at
//   10*log10(2/1.18) ~= 2.29 dB instead of the ideal 3.01 dB.
//
// Imbalanced + fully-correlated edge (a2 != 1, rho -> 1): perfectly correlated
// noise with unequal signal gains can be CANCELLED (x1 - x2/a2 removes the
// common noise), so the gain diverges (+Infinity). This is physically correct
// interference nulling and is returned as such.
export function combiningGainDb({ noiseCorr = 0, ampImbalanceDb = 0, snrDb = 10 } = {}) {
  const rho = Math.max(0, Math.min(1, noiseCorr));
  const a2 = Math.pow(10, ampImbalanceDb / 20);
  const a2sq = a2 * a2;
  const bestSingle = Math.max(1, a2sq);
  const num = 1 - 2 * rho * a2 + a2sq;
  const den = (1 - rho * rho) * bestSingle;
  let gainLin;
  if (den <= 0) {
    // rho -> 1 limit. Equal power (a2=1): num -> 0 too, limit is 2/(1+rho)=1.
    // Imbalanced: finite positive numerator over 0 -> perfect cancellation.
    gainLin = (Math.abs(a2 - 1) < 1e-12) ? 1 : Infinity;
  } else {
    gainLin = num / den;
  }
  return 10 * Math.log10(gainLin);
}

// ============================================================================
// 10. signalphysTests — self-tests. `approx(a,b,tol)` => |a-b| <= tol.
//     Returns [{name, ok}, ...].
// ============================================================================
export function signalphysTests(approx) {
  const out = [];
  const push = (name, ok) => out.push({ name, ok: !!ok });

  // --- combiningGainDb headline reference values ---
  push('combiningGainDb(noiseCorr:0) ~= 3.01 dB', approx(combiningGainDb({ noiseCorr: 0 }), 3.01, 0.05));
  push('combiningGainDb(noiseCorr:1) ~= 0 dB', approx(combiningGainDb({ noiseCorr: 1 }), 0, 0.05));

  // --- combiningGainDb monotonically decreasing over rho in [0,1] ---
  let mono = true;
  const pts = [0, 0.1, 0.18, 0.3, 0.5, 0.7, 0.9, 1.0];
  for (let i = 1; i < pts.length; i++) {
    if (!(combiningGainDb({ noiseCorr: pts[i] }) < combiningGainDb({ noiseCorr: pts[i - 1] }))) mono = false;
  }
  push('combiningGainDb strictly decreasing as noiseCorr 0->1', mono);

  // --- covariance is Hermitian: R21 == conj(R12) ---
  const draw = twoChannelIQ({ n: 1024, snrDb: 8, dPhiDeg: 35, noiseCorr: 0.184, seed: 12345 });
  const Rcov = covariance(draw.x1, draw.x2);
  push('covariance Hermitian: R21 == conj(R12)',
    approx(Rcov.R21.re, Rcov.R12.re, 1e-12) && approx(Rcov.R21.im, -Rcov.R12.im, 1e-12));

  // --- coherence of a signal with itself (no noise) == 1 ---
  const clean = twoChannelIQ({ n: 512, snrDb: 200, noiseCorr: 0, seed: 7 }).x1;
  push('coherence(x, x) ~= 1', approx(coherence(clean, clean), 1, 1e-9));

  // --- coherence of a two-channel draw lies in [0,1] ---
  const coh = coherence(draw.x1, draw.x2);
  push('coherence in [0,1] for a twoChannelIQ draw', coh >= -1e-9 && coh <= 1 + 1e-9);

  // --- eig2x2Hermitian: trace, det, non-negativity ---
  const ev = eig2x2Hermitian(Rcov);
  const trace = Rcov.R11 + Rcov.R22;
  const det = Rcov.R11 * Rcov.R22 - (Rcov.R12.re * Rcov.R12.re + Rcov.R12.im * Rcov.R12.im);
  push('eig: lambda1 + lambda2 == trace', approx(ev.lambda1 + ev.lambda2, trace, 1e-9));
  push('eig: lambda1 * lambda2 == det', approx(ev.lambda1 * ev.lambda2, det, 1e-9));
  push('eig: lambda1 >= lambda2 >= 0', ev.lambda1 >= ev.lambda2 && ev.lambda2 >= -1e-12);

  // --- twoChannelIQ determinism: same seed -> identical first sample ---
  const dA = twoChannelIQ({ n: 16, snrDb: 5, noiseCorr: 0.3, seed: 999 });
  const dB = twoChannelIQ({ n: 16, snrDb: 5, noiseCorr: 0.3, seed: 999 });
  push('twoChannelIQ deterministic: same seed -> identical first sample',
    dA.x1[0].re === dB.x1[0].re && dA.x1[0].im === dB.x1[0].im &&
    dA.x2[0].re === dB.x2[0].re && dA.x2[0].im === dB.x2[0].im);

  // --- adsbEnvelope peak-normalized to 1 (synthetic burst sanity) ---
  const env = adsbEnvelope(320);
  let emax = 0; for (let i = 0; i < env.length; i++) if (env[i] > emax) emax = env[i];
  push('adsbEnvelope peak-normalized to 1', approx(emax, 1, 1e-12));

  return out;
}
