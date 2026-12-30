// Grating-Cone Cathedral (PhasorLab Flagship B) — the verified ambiguity engine
// as an immersive 3D experience. Real 3-D ambiguity cones around the baseline
// axis, a translucent altitude slicing plane, live baseline controls (branches
// appear/disappear as spacing changes), measured vs synthetic phase, and the
// decoded ADS-B position shown SEPARATELY from the RF-derived surfaces.
// Lesson, experienced visually: a precise phase is NOT a precise position.
import { el, clear, slider, segmented, metric, h, note, expl } from "../ui.js";
import { makePlot, scene3dLayout, autoRotate, COL } from "../plot.js";
import { labHeader, provChip, registerSelfTest, approx } from "../provenance.js";
import {
  admissibleBranches, conicType, coneCurveENU, cOfTarget, wrapDeg, phaseFromC,
  unitBaseline, perpBasis, coneRing3D, ambiguityTests,
} from "../phasorlab/ambiguity.js";

const DEG = Math.PI / 180;
const RDISP = 150;                 // display radius, km
let DATA = {};
const P = { rec: "dec8", ac: 0, t: 0, Dlam: 12.0, psi: 130, alt: 8, src: "measured", synthPhi: 40, onlyTrue: false };
let rafStop = null;

async function load(rec) {
  if (DATA[rec]) return DATA[rec];
  const d = await (await fetch("data/" + rec + ".json")).json();
  d._list = (d.aircraft || []).filter(a => (a.meas || []).length >= 2 && (a.track || []).length >= 1).sort((a, b) => (b.n || 0) - (a.n || 0));
  DATA[rec] = d; return d;
}
const nearest = (track, t) => track.reduce((b, p) => Math.abs(p.t - t) < Math.abs(b.t - t) ? p : b, track[0]);
for (const [name, ok] of ambiguityTests(approx)) registerSelfTest("cathedral", name, () => ok);

export const cathedralLab = {
  id: "cathedral", name: "Grating-Cone Cathedral", icon: "⛨", tag: "3D ambiguity surfaces",
  flagship: true, mode: "plots", section: "PLAYGROUND", params: {},

  async panel(ctx) {
    const d = await load(P.rec);
    const sc = d.selfcal || { D_lam: 12, baseline_az_deg: 130, offset_deg: 0, residual_rms_deg: 90 };
    if (!this._init) { P.Dlam = sc.D_lam || 12; P.psi = sc.baseline_az_deg || 130; this._init = true; }
    const p = clear(ctx.els.params);
    p.append(labHeader("Grating-Cone Cathedral",
      "A 12-wavelength baseline turns one measured phase into a cathedral of nested cones — every one an equally valid direction. Slice it by altitude, rotate the baseline, change the spacing and watch the cones appear and vanish. The gold star is where the aircraft really is; the RF can't pick its cone.",
      { chips: ["real", "theory", "derived"], testGroup: "cathedral" }));

    p.append(segmented([{ v: "dec8", label: "Dec-8" }, { v: "dec14", label: "Dec-14" }], P.rec,
      (v) => { P.rec = v; P.ac = 0; P.t = 0; this._init = false; this.panel(ctx); }));
    p.append(segmented([{ v: "measured", label: "measured" }, { v: "synthetic", label: "synthetic" }], P.src,
      (v) => { P.src = v; this.panel(ctx); }));

    if (P.src === "measured") {
      const opts = d._list.map((a, i) => el("option", { value: String(i), text: `${a.icao}${a.callsign ? " · " + a.callsign.trim() : ""}` }));
      const sel = el("select", { class: "sel", onchange: (e) => { P.ac = +e.target.value; P.t = 0; this.panel(ctx); } }, opts);
      sel.value = String(Math.min(P.ac, d._list.length - 1));
      p.append(el("label", { class: "lbl", text: "aircraft" }), sel);
      const a = d._list[Math.min(P.ac, d._list.length - 1)];
      p.append(slider("measurement #", { min: 0, max: a.meas.length - 1, step: 1, value: Math.min(P.t, a.meas.length - 1), fmt: (v) => `${(+v) + 1}/${a.meas.length}` }, (v) => { P.t = v; this.update(ctx); }));
    } else {
      p.append(slider("synthetic phase φ", { min: -180, max: 180, step: 1, value: P.synthPhi, unit: "°", fmt: (v) => (+v).toFixed(0) }, (v) => { P.synthPhi = v; this.update(ctx); }));
    }

    p.append(slider("baseline D (λ)", { min: 2, max: 16, step: 0.1, value: P.Dlam, unit: "λ", fmt: (v) => (+v).toFixed(1) }, (v) => { P.Dlam = v; this.update(ctx); }));
    p.append(slider("baseline azimuth", { min: 0, max: 180, step: 1, value: P.psi, unit: "°", fmt: (v) => (+v).toFixed(0) }, (v) => { P.psi = v; this.update(ctx); }));
    p.append(slider("altitude slice", { min: 1, max: 13, step: 0.5, value: P.alt, unit: " km", fmt: (v) => (+v).toFixed(1) }, (v) => { P.alt = v; this.update(ctx); }));
    p.append(segmented([{ v: false, label: "all cones" }, { v: true, label: "true cone only" }], P.onlyTrue, (v) => { P.onlyTrue = v; this.update(ctx); }));
    p.append(el("button", { class: "btn sm", style: "margin-top:6px", text: "▶ reveal the ambiguity", onclick: () => { P.onlyTrue = true; this.update(ctx); setTimeout(() => { P.onlyTrue = false; this.update(ctx); }, 1400); } }));
    p.append(note("Try D ≈ 0.5λ: the cones collapse toward a single lobe — that's why real arrays use half-wavelength spacing. At 12λ you get the full grating cathedral.", false));
    this.update(ctx);
  },

  update(ctx) {
    const d = DATA[P.rec]; if (!d) return;
    const sc = d.selfcal || { offset_deg: 0, residual_rms_deg: 90 };
    const off = sc.offset_deg, Dlam = P.Dlam, psi = P.psi;
    let phi, azT = null, elT = null, grngKm = null, icao = "synthetic";
    if (P.src === "measured") {
      const a = d._list[Math.min(P.ac, d._list.length - 1)];
      const [tm, ph] = a.meas[Math.min(P.t, a.meas.length - 1)]; phi = ph; icao = a.icao;
      const tp = nearest(a.track, tm); azT = tp.az; elT = tp.el; grngKm = tp.grng != null ? tp.grng : tp.rng;
    } else { phi = P.synthPhi; }

    const branches = admissibleBranches(phi, Dlam, off);
    const cTrue = azT != null ? cOfTarget(azT, elT, psi) : null;
    let kT = -1;
    if (cTrue != null && branches.length) { kT = 0; for (let i = 1; i < branches.length; i++) if (Math.abs(branches[i].c - cTrue) < Math.abs(branches[kT].c - cTrue)) kT = i; }

    const b = unitBaseline(psi, 0), [e1, e2] = perpBasis(b);
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    const host = makePlot(grid, "cath3d", true); host.classList.add("tall");
    const data = [];

    // nested ambiguity cones (rim circles, ground-clipped)
    const show = P.onlyTrue && kT >= 0 ? [branches[kT]] : branches;
    show.forEach((br) => {
      const isT = kT >= 0 && br === branches[kT];
      const ring = coneRing3D(br.c, b, e1, e2, RDISP, 72, true);
      data.push({ type: "scatter3d", mode: "lines", x: ring.x, y: ring.y, z: ring.z,
        line: { color: isT ? COL.src : COL.a, width: isT ? 5 : 2 }, opacity: isT ? 1 : 0.22,
        name: isT ? `true cone (m=${br.m})` : `m=${br.m}`, showlegend: false, hoverinfo: "name",
        connectgaps: false });
      // spokes for the true cone (make it read as a cone, not just a rim)
      if (isT) for (let q = 0; q < ring.x.length; q += 12) if (ring.x[q] != null)
        data.push({ type: "scatter3d", mode: "lines", x: [0, ring.x[q]], y: [0, ring.y[q]], z: [0, ring.z[q]], line: { color: COL.src, width: 2 }, opacity: 0.5, showlegend: false, hoverinfo: "skip" });
    });

    // translucent altitude slice plane
    const g = [-RDISP, RDISP];
    data.push({ type: "surface", x: g, y: g, z: [[P.alt, P.alt], [P.alt, P.alt]], showscale: false,
      colorscale: [[0, "rgba(90,169,255,0.12)"], [1, "rgba(90,169,255,0.12)"]], opacity: 0.35, hoverinfo: "skip", contours: { z: { show: false } } });

    // slice intersections (where each shown cone meets the plane) — bright, on the plane
    show.forEach((br) => {
      const isT = kT >= 0 && br === branches[kT];
      const cur = coneCurveENU({ c: br.c, psiDeg: psi, dzM: P.alt * 1000, halfWidthM: RDISP * 1000, nPts: 90 });
      data.push({ type: "scatter3d", mode: "lines", x: cur.E.map(v => v / 1000), y: cur.N.map(v => v / 1000), z: cur.E.map(() => P.alt),
        line: { color: isT ? "#ffe08a" : "#7fe9d6", width: isT ? 4 : 1.5 }, opacity: isT ? 1 : 0.5, showlegend: false, hoverinfo: "skip" });
    });

    // baseline axis (symbolic — exaggerated; real baseline is ~3.3 m) + antennas + receiver
    const BL = 26;
    data.push({ type: "scatter3d", mode: "lines", x: [-b[0] * BL, b[0] * BL], y: [-b[1] * BL, b[1] * BL], z: [0.2, 0.2], line: { color: COL.good, width: 5 }, name: "baseline axis", showlegend: false, hoverinfo: "name" });
    data.push({ type: "scatter3d", mode: "markers", x: [-b[0] * BL / 2, b[0] * BL / 2], y: [-b[1] * BL / 2, b[1] * BL / 2], z: [0.2, 0.2], marker: { color: COL.good, size: 4, symbol: "square" }, showlegend: false, hoverinfo: "skip" });
    data.push({ type: "scatter3d", mode: "markers+text", x: [0], y: [0], z: [0.2], marker: { color: COL.good, size: 6, symbol: "diamond" }, text: ["RX"], textposition: "bottom center", textfont: { color: COL.good, size: 11 }, showlegend: false, hoverinfo: "skip" });

    // decoded ADS-B truth — shown SEPARATELY from the RF surfaces
    if (azT != null) {
      const ex = grngKm * Math.sin(azT * DEG), ny = grngKm * Math.cos(azT * DEG);
      data.push({ type: "scatter3d", mode: "markers+text", x: [ex], y: [ny], z: [P.alt], marker: { color: COL.src, size: 7, symbol: "diamond", line: { color: "#000", width: 1 } }, text: [icao + " (ADS-B)"], textposition: "top center", textfont: { color: COL.src, size: 11 }, showlegend: false, hoverinfo: "text" });
    }

    const title = `${branches.length} ambiguity cones · ${P.src === "measured" ? icao : "synthetic φ=" + phi + "°"}`;
    const layout = scene3dLayout(title, { xlabel: "East (km)", ylabel: "North (km)", zlabel: "alt (km)", cube: false, eye: { x: 1.5, y: 1.4, z: 0.85 } });
    layout.scene.zaxis.range = [0, 14];
    window.Plotly.react(host, data, layout, { displayModeBar: false, responsive: true })
      .then(() => { if (rafStop) rafStop(); rafStop = autoRotate(host, { period: 34 }); });

    // results
    res.append(h("Dynamic ambiguity (3D)"));
    res.append(metric("ambiguity cones", String(branches.length), { sub: `at D=${Dlam.toFixed(1)}λ — computed, not fixed`, cls: "big" }));
    const row = el("div", { class: "metric-row" });
    row.append(metric(P.src === "measured" ? "measured φ" : "synthetic φ", phi.toFixed(0) + "°", { sub: P.src === "measured" ? "REAL" : "SYNTHETIC" }));
    if (kT >= 0) row.append(metric("true cone", "m=" + branches[kT].m, { sub: conicType(branches[kT].c) + " slice" }));
    row.append(metric("slice", P.alt.toFixed(1) + " km", { sub: "altitude plane" }));
    res.append(row);
    res.append(expl("What you are seeing",
      "Each cone is one admissible direction for the measured phase — all of them reproduce it exactly. The bright curve on the blue plane is where that cone crosses the aircraft's altitude. The gold ADS-B star sits on just one; from phase alone the receiver cannot tell which. Shrink D toward 0.5λ and the cathedral collapses to a single lobe — that is why real arrays use half-wavelength spacing."));
    res.append(note(P.src === "measured"
      ? "Cones & slices are THEORY surfaces from the measured phase. The ADS-B star is decoded position, shown only as ground truth — never used to build the cones. Self-cal residual this session ±" + Math.round(sc.residual_rms_deg) + "°."
      : "Synthetic phase — no aircraft. Explore how the cone count and geometry depend on phase and baseline.", false));
  },

  deactivate() { if (rafStop) { rafStop(); rafStop = null; } },
};
