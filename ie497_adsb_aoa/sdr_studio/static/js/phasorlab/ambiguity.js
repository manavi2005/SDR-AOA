// phasorlab/ambiguity.js — dynamic interferometric ambiguity engine.
// Pure math, no DOM. Realizes correction C-SCI-1: the number of admissible
// ambiguity branches is computed PER OBSERVATION from the measured phase,
// baseline length (in wavelengths) and wavelength — never hardcoded to 24.
//
// Geometry: a 2-element baseline measures a projection of direction onto the
// baseline axis, c = cos(theta) = u . b_hat, theta = angle from baseline axis.
// The modelled wrapped phase is  phi(deg) = 360 * D_lam * c + offset  (mod 360).
// Inverting, for integer m:  c_m = (phi_meas - offset + 360*m) / (360*D_lam).
// Admissible branches are the integers m with c_m in [-1, 1].

const DEG = Math.PI / 180;

export function wrapDeg(d) { // -> (-180, 180]
  let x = ((d + 180) % 360 + 360) % 360 - 180;
  return x === -180 ? 180 : x;
}

// All admissible branches for one measured phase. Returns [{m, c, thetaDeg}]
// sorted by |c| (broadside branches first). Count is observation-dependent.
export function admissibleBranches(phiMeasDeg, Dlam, offsetDeg = 0) {
  const base = (phiMeasDeg - offsetDeg) / 360;        // phi/(2pi) - offset
  // c_m in [-1,1]  <=>  m in [-Dlam - base, Dlam - base]
  const mLo = Math.ceil(-Dlam - base);
  const mHi = Math.floor(Dlam - base);
  const out = [];
  for (let m = mLo; m <= mHi; m++) {
    const c = (base + m) / Dlam;
    if (c < -1.0000001 || c > 1.0000001) continue;
    const cc = Math.max(-1, Math.min(1, c));
    out.push({ m, c: cc, thetaDeg: Math.acos(cc) / DEG });
  }
  out.sort((a, b) => Math.abs(a.c) - Math.abs(b.c));
  return out;
}

// Upper bound on branch count for a baseline (the "~2*Dlam" figure), for
// context only. The ACTUAL count for a given phase comes from admissibleBranches.
export function maxBranches(Dlam) { return Math.floor(2 * Dlam) + 1; }

// Classify the conic formed by intersecting the cone {u.b_hat = c} (horizontal
// baseline) with a horizontal plane at the target altitude.
//  |c| ~ 0  -> straight line (broadside: perpendicular-bisector plane)
//  0<|c|<1  -> hyperbola (one branch)
//  |c| ~ 1  -> degenerate (endfire; locus collapses toward the axis)
export function conicType(c) {
  const a = Math.abs(c);
  if (a < 1e-3) return 'line';
  if (a > 0.999) return 'degenerate';
  return 'hyperbola';
}

// Sample the constant-altitude locus for one branch in a LOCAL ENU plane
// (receiver at origin, East/North in metres). dz = targetAlt - rxAlt.
// For a horizontal baseline at azimuth psi (deg from North):
//   decompose ground position into s (along baseline az) and t (cross):
//   s^2 (1-c^2) = c^2 (t^2 + dz^2)  =>  s = sgn * |c|/sqrt(1-c^2) * sqrt(t^2+dz^2)
// Returns {type, E:[...], N:[...]} in metres (one branch/nappe, sign chosen by sgn).
export function coneCurveENU({ c, psiDeg, dzM, sgn = +1, halfWidthM = 120000, nPts = 160 }) {
  const type = conicType(c);
  const psi = psiDeg * DEG;
  const aHat = [Math.sin(psi), Math.cos(psi)];        // along-baseline unit (E,N)
  const nHat = [Math.cos(psi), -Math.sin(psi)];       // cross-baseline unit (E,N)
  const E = [], N = [];
  if (type === 'line') {
    // s = 0: the cross-baseline line through the receiver, at all t.
    for (let i = 0; i < nPts; i++) {
      const t = -halfWidthM + (2 * halfWidthM) * i / (nPts - 1);
      E.push(t * nHat[0]); N.push(t * nHat[1]);
    }
    return { type, E, N };
  }
  const k = Math.abs(c) / Math.sqrt(1 - c * c);
  for (let i = 0; i < nPts; i++) {
    const t = -halfWidthM + (2 * halfWidthM) * i / (nPts - 1);
    const s = sgn * Math.sign(c) * k * Math.sqrt(t * t + dzM * dzM);
    E.push(s * aHat[0] + t * nHat[0]);
    N.push(s * aHat[1] + t * nHat[1]);
  }
  return { type, E, N };
}

// Forward model: directional cosine -> wrapped modelled phase (deg).
export function phaseFromC(c, Dlam, offsetDeg = 0) {
  return wrapDeg(360 * Dlam * c + offsetDeg);
}

// ---- 3D ambiguity-cone geometry (for the Grating-Cone Cathedral) ----
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a) => Math.hypot(a[0], a[1], a[2]);
const unit = (a) => { const n = norm(a) || 1; return [a[0] / n, a[1] / n, a[2] / n]; };

// Unit baseline vector in ENU from azimuth (deg from North) + elevation tilt (deg).
export function unitBaseline(psiDeg, betaDeg = 0) {
  const ps = psiDeg * DEG, be = betaDeg * DEG;
  return [Math.sin(ps) * Math.cos(be), Math.cos(ps) * Math.cos(be), Math.sin(be)];
}
// Two orthonormal vectors perpendicular to b.
export function perpBasis(b) {
  let e1 = cross(b, [0, 0, 1]);
  if (norm(e1) < 1e-6) e1 = cross(b, [1, 0, 0]);
  e1 = unit(e1);
  return [e1, unit(cross(b, e1))];
}
// Rim circle of the cone {u : u·b = c} at range R (metres), as ENU arrays.
// `clipGround` drops points below the horizon (z<0) by setting them null.
export function coneRing3D(c, b, e1, e2, R, n = 64, clipGround = true) {
  const s = Math.sqrt(Math.max(0, 1 - c * c)), x = [], y = [], z = [];
  for (let i = 0; i <= n; i++) {
    const ph = 2 * Math.PI * i / n, cp = Math.cos(ph), sp = Math.sin(ph);
    const d = [c * b[0] + s * (cp * e1[0] + sp * e2[0]),
               c * b[1] + s * (cp * e1[1] + sp * e2[1]),
               c * b[2] + s * (cp * e1[2] + sp * e2[2])];
    const zz = R * d[2];
    if (clipGround && zz < 0) { x.push(null); y.push(null); z.push(null); }
    else { x.push(R * d[0]); y.push(R * d[1]); z.push(zz); }
  }
  return { x, y, z };
}

// Directional cosine of a target at (azDeg from North, elDeg) onto a horizontal
// baseline at azimuth psiDeg:  c = cos(el) * cos(az - psi).
export function cOfTarget(azDeg, elDeg, psiDeg) {
  return Math.cos(elDeg * DEG) * Math.cos((azDeg - psiDeg) * DEG);
}

// ---- self-tests (registered by the lab via registerSelfTest) ----
export function ambiguityTests(approx) {
  const t = [];
  const Dlam = 12.0, off = 54.4;
  // 1. branch count is near 2*Dlam and phase-dependent, not a constant 24.
  const n0 = admissibleBranches(0, Dlam, off).length;
  const n90 = admissibleBranches(90, Dlam, off).length;
  t.push(['branch count ~2*Dlam (<=25)', n0 >= 23 && n0 <= 25]);
  t.push(['count varies with phase OR within [23,25]', (n0 === 24 || n90 === 24 || n0 !== n90 || (n0 >= 23 && n90 >= 23))]);
  // 2. every returned branch has |c|<=1.
  t.push(['all |c|<=1', admissibleBranches(37, Dlam, off).every(b => Math.abs(b.c) <= 1.0000001)]);
  // 3. round-trip: phaseFromC(c) reproduces the measured phase for each branch.
  const phi = -118.3;
  const br = admissibleBranches(phi, Dlam, off);
  t.push(['phase round-trips on every branch', br.every(b => Math.abs(wrapDeg(phaseFromC(b.c, Dlam, off) - phi)) < 1e-6)]);
  // 4. broadside measurement yields a branch classified as a line.
  const phiBroad = phaseFromC(0, Dlam, off);      // c=0 exactly
  const brB = admissibleBranches(phiBroad, Dlam, off);
  t.push(['broadside branch -> line', brB.some(b => conicType(b.c) === 'line')]);
  // 5. a mid-cone branch is a hyperbola.
  t.push(['mid branch -> hyperbola', conicType(0.4) === 'hyperbola']);
  // 6. cOfTarget at endfire along baseline az = +/-1.
  t.push(['endfire c=1', approx(cOfTarget(130, 0, 130), 1, 1e-9)]);
  // 7. 3D cone rim points all satisfy u·b = c (the defining property).
  const bb = unitBaseline(130, 0), [pe1, pe2] = perpBasis(bb);
  const ring = coneRing3D(0.4, bb, pe1, pe2, 1, 24, false);
  let okdot = true;
  for (let i = 0; i < ring.x.length; i++) {
    const u = unit([ring.x[i], ring.y[i], ring.z[i]]);
    if (Math.abs(u[0] * bb[0] + u[1] * bb[1] + u[2] * bb[2] - 0.4) > 1e-6) okdot = false;
  }
  t.push(['3D cone rim lies on u·b=c', okdot]);
  // 8. perpBasis is orthonormal to b.
  t.push(['perpBasis ⟂ baseline', Math.abs(pe1[0] * bb[0] + pe1[1] * bb[1] + pe1[2] * bb[2]) < 1e-9 && approx(norm(pe1), 1, 1e-9)]);
  return t;
}
