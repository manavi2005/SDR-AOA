// phasorlab/infophys.js — "information collapse" engine for the ADS-B
// localization lab. Pure math, no DOM / no I/O. Teaches why tens of thousands
// of raw bursts are worth only ~13 effective INDEPENDENT looks for localizing /
// characterizing the receiver.
//
// The chain of losses (all standard survey/estimation statistics):
//   1. CLUSTER correlation — most bursts come from the SAME few aircraft, so
//      they are not independent samples. Captured by the survey design effect
//      deff = 1 + (mbar-1)*ICC, giving ESS_cluster = N / deff.
//   2. ANGULAR concentration — the aircraft sit in a narrow bearing sector, so
//      they probe the receiver geometry from nearly one direction. Captured by
//      a bearing-diversity factor that collapses ESS_cluster down to the
//      "weak"/independent-look count.
//
// VERIFIED reference numbers (two real recordings; do NOT invent others):
//   dec8 : N=25214, nac=124, ICC=0.901  -> ESS_cluster≈137, ESS_weak≈13
//   dec14: N= 5890, nac= 61, ICC=0.946
//   Design finding: re-partitioning the SAME traffic (same N) into 4 balanced
//   angular sectors restores effective looks from ≈13 toward ≈55. The limit is
//   GEOMETRY (angular diversity), NOT sample count — this is an EMPIRICAL
//   result, not a fundamental wall. km-scale localization here is
//   geometry/ESS-limited and fixable by adding angular diversity.
//
// Parts 1 (cluster) are textbook. The angular mapping (parts 5-6) is a
// transparent, MONOTONIC, DERIVED/CALIBRATED illustrative model: its constants
// are fit to the measured anchors (137 -> 13 ; 137,4 sectors -> 55). It is NOT
// a unique first-principles law — it is a documented teaching model that
// reproduces the measured anchors.

const DEG = Math.PI / 180;

// ---------------------------------------------------------------------------
// 1-4. Cluster design effect and effective sample size (textbook statistics).
// ---------------------------------------------------------------------------

// Mean cluster size: average number of bursts per aircraft cluster.
export function meanClusterSize(N, nac) {
  return N / nac;
}

// Survey design effect for one-stage cluster sampling with intra-cluster
// correlation `icc`:  deff = 1 + (mbar - 1) * icc,  mbar = N/nac.
// icc=0 -> deff=1 (independent); icc=1 -> deff=mbar (each cluster == 1 look).
export function designEffect(N, nac, icc) {
  const mbar = meanClusterSize(N, nac);
  return 1 + (mbar - 1) * icc;
}

// Effective sample size after cluster correlation:  ESS_cluster = N / deff.
// Check (dec8): mbar=25214/124=203.339; deff=1+202.339*0.901=183.33;
//               ESS=25214/183.33 ≈ 137.5 ✓
export function essCluster(N, nac, icc) {
  return N / designEffect(N, nac, icc);
}

// Kish effective sample size of a weight vector:  ESS = (Σw)^2 / Σ(w^2).
// Uniform weights -> ESS = count; weight concentrated on one item -> ESS = 1.
export function essWeights(weights) {
  let s = 0, s2 = 0;
  for (let i = 0; i < weights.length; i++) {
    const w = weights[i];
    s += w;
    s2 += w * w;
  }
  return s2 === 0 ? 0 : (s * s) / s2;
}

// ---------------------------------------------------------------------------
// 5-6. Angular diversity (DERIVED/CALIBRATED illustrative model).
// ---------------------------------------------------------------------------
//
// Physical basis (why spread matters): to localize the RECEIVER from bearings
// to aircraft, each aircraft gives a line-of-position. The 2-D Fisher
// information from bearings spread over an arc of full-width w (radians),
// centered anywhere, has its SMALLER (binding, GDOP-limiting) eigenvalue
// proportional to  (1 - sinc(w)),  where sinc(w)=sin(w)/w. This is exactly the
// circular variance of a uniform arc of width w:
//   narrow sector (w->0): 1 - sinc(w) ≈ w^2/6  -> tiny -> few independent looks
//   half circle  (w=π)  : 1 - sinc(π) = 1       -> saturates at full diversity
// so the factor is monotonic increasing in spread on (0, 180°].
//
// MEASURED_SPREAD_DEG is the representative bearing span of the traffic blob in
// the verified recordings; treated as the single-sector ("concentrated") case.
const MEASURED_SPREAD_DEG = 45; // representative traffic bearing span (single sector)

// Verified anchors used ONLY to fix the calibration constants below.
const ANCHOR_ESS = 137;         // ESS_cluster for dec8 (≈137)
const ANCHOR_WEAK = 13;         // ESS_weak (independent looks) for dec8
const ANCHOR_SECTORS = 4;       // sectoring anchor: 4 balanced sectors
const ANCHOR_SECTOR_LOOKS = 55; // looks restored at 4 sectors (≈55)

// Circular-variance / smaller-GDOP-eigenvalue factor of a uniform bearing arc
// of full width `spreadDeg`. Clamped to [0,1]: diversity saturates at a half
// circle (w=π) and cannot exceed full independence.
function angVar(spreadDeg) {
  const w = Math.abs(spreadDeg) * DEG;
  if (w === 0) return 0;
  const f = 1 - Math.sin(w) / w;
  return f < 0 ? 0 : f > 1 ? 1 : f;
}

// CALIBRATED constant (DERIVED, not first-principles): the circular-variance
// GDOP factor gets us most of the way (angVar(45°)≈0.0997); KANG≈0.95 is the
// small multiplicative correction that lands angularLooks(137, 45°) exactly on
// the measured ESS_weak≈13. Computed from the anchors, not hand-typed.
const KANG = ANCHOR_WEAK / (ANCHOR_ESS * angVar(MEASURED_SPREAD_DEG));

// Effective INDEPENDENT looks after angular concentration of a single sector.
//   looks = ESS_cluster * KANG * (1 - sinc(spread))
// Small span -> few looks; by calibration angularLooks(137, 45°) = 13.
export function angularLooks(essClusterVal, spreadDeg) {
  return essClusterVal * KANG * angVar(spreadDeg);
}

// CALIBRATED between-sector recovery fraction (DERIVED from the 4-sector
// anchor). Splitting the SAME traffic into n balanced angular sectors resolves
// n distinct look-directions across the span; this recovers a fraction of the
// looks lost to concentration. Modeled as:
//   between(n) = (ESS_cluster - within) * BCAL * (1 - 1/n)
// which is 0 at n=1 (so sectorLooks == angularLooks) and saturates below
// ESS_cluster as n grows (geometry still limits — never full independence).
const _WITHIN_ANCHOR = ANCHOR_ESS * KANG * angVar(MEASURED_SPREAD_DEG); // = 13
const BCAL = (ANCHOR_SECTOR_LOOKS - _WITHIN_ANCHOR) /
             ((ANCHOR_ESS - _WITHIN_ANCHOR) * (1 - 1 / ANCHOR_SECTORS));

// Effective looks when the SAME traffic (same N, same span) is split into
// `nSectors` angular sectors. Sums the single-sector "within" diversity and the
// recovered "between-sector" diversity. Monotonic increasing in nSectors;
// equals angularLooks at nSectors=1; by calibration ≈55 at (137, 4, 45°).
export function sectorLooks(essClusterVal, nSectors, spreadDeg) {
  const within = angularLooks(essClusterVal, spreadDeg);
  const n = Math.max(1, nSectors);
  const between = (essClusterVal - within) * BCAL * (1 - 1 / n);
  return within + between;
}

// ---------------------------------------------------------------------------
// 7. Funnel stages for the collapse visualization.
// ---------------------------------------------------------------------------
// Ordered by the narrative raw -> aircraft -> independent-looks. Note that
// ESS_cluster (≈137) is LARGER than nac (124): they measure different things
// (cluster-corrected effective looks vs. raw cluster count), so this is NOT a
// forced-monotonic funnel — each stage is labeled honestly for what it is.
export function collapseStages(rec) {
  const essC = (rec.essCluster != null) ? rec.essCluster : essCluster(rec.N, rec.nac, rec.icc);
  const weak = (rec.essWeak != null) ? rec.essWeak : angularLooks(essC, MEASURED_SPREAD_DEG);
  return [
    { label: 'raw bursts', count: rec.N },
    { label: 'per-aircraft clusters', count: rec.nac },
    { label: 'cluster-effective looks', count: Math.round(essC) },
    { label: 'independent looks (geometry-limited)', count: Math.round(weak) },
  ];
}

// ---------------------------------------------------------------------------
// 8. The two verified recordings. Only N, nac, icc (and dec8's ESS_weak anchor)
//    are hard-coded; essCluster is COMPUTED via the function above.
// ---------------------------------------------------------------------------
export const RECORDINGS = {
  dec8: {
    N: 25214, nac: 124, icc: 0.901,
    essCluster: essCluster(25214, 124, 0.901), // ≈137.5 (computed)
    essWeak: 13,                               // measured anchor
    label: 'Dec 8',
  },
  dec14: {
    N: 5890, nac: 61, icc: 0.946,
    essCluster: essCluster(5890, 61, 0.946),   // computed (no ESS_weak anchor)
    label: 'Dec 14',
  },
};

// Expose the calibration inputs so the UI / provenance layer can show that the
// angular constants are DERIVED from the measured anchors, not first-principles.
export const CALIBRATION = {
  measuredSpreadDeg: MEASURED_SPREAD_DEG,
  KANG, BCAL,
  anchors: { essCluster: ANCHOR_ESS, essWeak: ANCHOR_WEAK, sectors: ANCHOR_SECTORS, sectorLooks: ANCHOR_SECTOR_LOOKS },
  note: 'angVar = 1 - sinc(spread) is the circular-variance / smaller-GDOP-eigenvalue of a uniform bearing arc; KANG and BCAL are CALIBRATED to the measured anchors (137->13; 137,4->55). DERIVED/ILLUSTRATIVE, not a unique first-principles law.',
};

// ---------------------------------------------------------------------------
// 9. Self-tests. Returns [{name, ok}]. `approx(a,b,tol)` -> boolean.
// ---------------------------------------------------------------------------
export function infophysTests(approx) {
  const t = [];
  const push = (name, ok) => t.push({ name, ok: !!ok });

  const N = 25214, nac = 124, icc = 0.901, spread = MEASURED_SPREAD_DEG;

  // essCluster(25214,124,0.901) ≈ 137 (tol 3)
  push('essCluster(dec8) ≈ 137', approx(essCluster(N, nac, icc), 137, 3));

  // designEffect icc=0 -> 1, so essCluster(N,nac,0) === N
  push('designEffect(icc=0) === 1', designEffect(N, nac, 0) === 1);
  push('essCluster(icc=0) === N', essCluster(N, nac, 0) === N);

  // icc=1 collapses to cluster count: ESS = N/mbar = nac
  push('essCluster(icc=1) ≈ nac', approx(essCluster(N, nac, 1), nac, 1e-6));

  // essCluster monotonically decreasing in icc on [0,1]
  let monoIcc = true, prevIcc = Infinity;
  for (let k = 0; k <= 10; k++) {
    const v = essCluster(N, nac, k / 10);
    if (v >= prevIcc) monoIcc = false;
    prevIcc = v;
  }
  push('essCluster strictly decreasing in icc', monoIcc);

  // Kish ESS: uniform ones(n) -> n ; concentrated -> 1
  const ones = (n) => Array.from({ length: n }, () => 1);
  push('essWeights(ones(7)) === 7', essWeights(ones(7)) === 7);
  push('essWeights([1,0,0,0,0]) === 1', essWeights([1, 0, 0, 0, 0]) === 1);

  // angularLooks(137, measured spread) ≈ 13 (tol 3)
  push('angularLooks(137, spread) ≈ 13', approx(angularLooks(137, spread), 13, 3));

  // sectorLooks(137, 4, spread) ≈ 55 (tol 8) ; sectorLooks(…,1,…) == angularLooks
  push('sectorLooks(137, 4, spread) ≈ 55', approx(sectorLooks(137, 4, spread), 55, 8));
  push('sectorLooks(137, 1, spread) == angularLooks(137, spread)',
       approx(sectorLooks(137, 1, spread), angularLooks(137, spread), 1e-9));

  // sectorLooks increasing in nSectors
  let monoSec = true, prevSec = -Infinity;
  for (const n of [1, 2, 3, 4, 6, 8, 16]) {
    const v = sectorLooks(137, n, spread);
    if (v <= prevSec) monoSec = false;
    prevSec = v;
  }
  push('sectorLooks strictly increasing in nSectors', monoSec);

  // sectoring never fabricates full independence (stays below ESS_cluster)
  push('sectorLooks(137, 64, spread) < 137', sectorLooks(137, 64, spread) < 137);

  return t;
}
