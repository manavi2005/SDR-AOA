// arrayfactor.js
// THEORY / DERIVED PATTERN -- NOT A MEASUREMENT.
// Computes the array factor power pattern |AF|^2 of N ideal isotropic point
// elements for a coherent receive array with unit element weights. This is the
// standard textbook array-factor result; it does NOT model real element
// patterns, mutual coupling, polarization, impedance, or any measured/
// calibrated gain. Treat all numbers here as geometry-derived theory.
// Units: element positions in metres (ENU), wavelength in metres, az/el degrees.
// AF(az,el) = sum_n exp(j * (2*pi/lambda) * (r_n . u(az,el))),
//   u = [sin(az)cos(el), cos(az)cos(el), sin(el)]  (az from North, el up).

const DEG = Math.PI / 180;

function unit(azDeg, elDeg) {
  const a = azDeg * DEG, e = elDeg * DEG, ce = Math.cos(e);
  return [Math.sin(a) * ce, Math.cos(a) * ce, Math.sin(e)]; // E, N, U
}

export function arrayFactorField(ants, lambda = 0.2750, opts = {}) {
  const nAz = opts.nAz ?? 72, nEl = opts.nEl ?? 24, floorDb = opts.floorDb ?? -30;
  const az = new Array(nAz), el = new Array(nEl), g = new Array(nEl);
  for (let i = 0; i < nAz; i++) az[i] = i * 360 / nAz;
  for (let j = 0; j < nEl; j++) el[j] = nEl > 1 ? j * 90 / (nEl - 1) : 0;
  if (!ants || ants.length < 2) {              // single isotropic element -> flat
    for (let j = 0; j < nEl; j++) g[j] = new Array(nAz).fill(0);
    return { az, el, g };
  }
  const k = 2 * Math.PI / lambda;
  const pow = new Array(nEl);
  let peak = 0;
  for (let j = 0; j < nEl; j++) {
    const row = new Array(nAz);
    for (let i = 0; i < nAz; i++) {
      const u = unit(az[i], el[j]);
      let re = 0, im = 0;
      for (let n = 0; n < ants.length; n++) {
        const r = ants[n];
        const ph = k * (r[0] * u[0] + r[1] * u[1] + r[2] * u[2]);
        re += Math.cos(ph); im += Math.sin(ph);
      }
      const p = re * re + im * im;
      row[i] = p;
      if (p > peak) peak = p;
    }
    pow[j] = row;
  }
  for (let j = 0; j < nEl; j++) {
    const row = new Array(nAz);
    for (let i = 0; i < nAz; i++) {
      let db = 10 * Math.log10(pow[j][i] / peak); // peak-normalize to 0 dB
      if (!isFinite(db) || db < floorDb) db = floorDb;
      row[i] = db;
    }
    g[j] = row;
  }
  return { az, el, g };
}

function ramp(t) { // perceptual cyan -> green -> amber (NOT jet/rainbow)
  if (t < 0) t = 0; else if (t > 1) t = 1;
  const c0 = [0.00, 0.80, 0.90], c1 = [0.25, 0.85, 0.30], c2 = [0.98, 0.70, 0.10];
  if (t < 0.5) { const s = t / 0.5; return [c0[0] + (c1[0] - c0[0]) * s, c0[1] + (c1[1] - c0[1]) * s, c0[2] + (c1[2] - c0[2]) * s]; }
  const s = (t - 0.5) / 0.5; return [c1[0] + (c2[0] - c1[0]) * s, c1[1] + (c2[1] - c1[1]) * s, c1[2] + (c2[2] - c1[2]) * s];
}

export function lobeMeshData(field, opts = {}) {
  const floorDb = opts.floorDb ?? -30, scale = opts.scale ?? 1;
  const { az, el, g } = field;
  const nAz = az.length, nEl = el.length, nVerts = nAz * nEl;
  const positions = new Float32Array(nVerts * 3);
  const colors = new Float32Array(nVerts * 3);
  for (let j = 0; j < nEl; j++) {
    for (let i = 0; i < nAz; i++) {
      const idx = j * nAz + i, db = g[j][i];
      const t = (db - floorDb) / (0 - floorDb);        // 0 at floor, 1 at peak
      const rad = Math.max(0.02, t) * scale;
      const u = unit(az[i], el[j]);
      positions[idx * 3] = rad * u[0]; positions[idx * 3 + 1] = rad * u[1]; positions[idx * 3 + 2] = rad * u[2];
      const col = ramp(t);
      colors[idx * 3] = col[0]; colors[idx * 3 + 1] = col[1]; colors[idx * 3 + 2] = col[2];
    }
  }
  const tris = [];
  for (let j = 0; j < nEl - 1; j++) {
    for (let i = 0; i < nAz; i++) {
      const iN = (i + 1) % nAz; // wrap az seam -> watertight around the circle
      const v00 = j * nAz + i, v01 = j * nAz + iN, v10 = (j + 1) * nAz + i, v11 = (j + 1) * nAz + iN;
      tris.push(v00, v10, v11, v00, v11, v01);
    }
  }
  return { positions, colors, indices: new Uint32Array(tris) };
}

export function directivityEstimate(field) { // rough, honest approximate label only
  const { el, g } = field;
  const nEl = el.length, nAz = g[0].length;
  let sum = 0, wsum = 0, maxLin = 0;
  for (let j = 0; j < nEl; j++) {
    const w = Math.cos(el[j] * DEG); // approx solid-angle weight on the hemisphere
    for (let i = 0; i < nAz; i++) {
      const lin = Math.pow(10, g[j][i] / 10);
      if (lin > maxLin) maxLin = lin;
      sum += lin * w; wsum += w;
    }
  }
  return 10 * Math.log10(maxLin / (sum / wsum));
}

function countLobes(field, elIndex, threshDb) { // contiguous above-threshold runs around the az circle
  const row = field.g[elIndex], n = row.length, above = row.map(v => v > threshDb);
  if (above.every(x => x)) return 1;
  let count = 0;
  for (let i = 0; i < n; i++) if (above[i] && !above[(i - 1 + n) % n]) count++;
  return count;
}

export function arrayfactorTests(approx) {
  const tests = [];
  const half = arrayFactorField([[0, 0, 0], [0.1375, 0, 0]]);       // lambda/2 along East
  const far = arrayFactorField([[0, 0, 0], [3.30, 0, 0]]);          // 12 lambda along East
  const nHalf = countLobes(half, 0, -3), nFar = countLobes(far, 0, -3);
  tests.push(["lambda/2: one broad main-lobe arc (1-2 regions)", nHalf >= 1 && nHalf <= 2]);
  tests.push(["12-lambda: many grating lobes (>> lambda/2)", nFar > nHalf && nFar >= 6]);

  const pair = half;
  const square = arrayFactorField([[0, 0, 0], [0.1375, 0, 0], [0, 0.1375, 0], [0.1375, 0.1375, 0]]);
  tests.push(["adding elements raises directivity", directivityEstimate(square) > directivityEstimate(pair)]);

  const mesh = lobeMeshData(half);
  const nVerts = half.az.length * half.el.length;
  let idxOk = true;
  for (let i = 0; i < mesh.indices.length; i++) if (mesh.indices[i] >= nVerts) { idxOk = false; break; }
  tests.push(["mesh positions.length===colors.length & all indices < nVerts", mesh.positions.length === mesh.colors.length && idxOk]);

  let peak = -Infinity, allAbove = true;
  for (let j = 0; j < half.el.length; j++) for (let i = 0; i < half.az.length; i++) {
    const v = half.g[j][i]; if (v > peak) peak = v; if (v < -30) allAbove = false;
  }
  tests.push(["peak is exactly 0 dB and all values >= floorDb", approx(peak, 0, 1e-6) && allAbove]);

  return tests;
}
