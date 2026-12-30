// Ambiguity Cones (PhasorLab E01, honest core) — DYNAMIC branch count.
// Static-safe: reads real per-aircraft measured phase from dec8.json/dec14.json
// and shows the admissible interferometric branches for ONE 12λ baseline.
// Realizes corrections C-SCI-1 (branch count computed per observation, not "24")
// and C-SCI-2 (a sharp phase does NOT pick a direction — truth sits on one of
// many phase-identical branches; only geometry/extra cues break the tie).
import { el, clear, slider, segmented, metric, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, COL } from "../plot.js";
import { SYS } from "../findings.js";
import { labHeader, provChip, registerSelfTest, approx } from "../provenance.js";
import {
  admissibleBranches, conicType, coneCurveENU, phaseFromC, cOfTarget, wrapDeg, ambiguityTests,
} from "../phasorlab/ambiguity.js";

const DEG = Math.PI / 180;
let DATA = {};                 // cache of {dec8, dec14}
const P = { rec: "dec8", ac: 0, t: 0, Dlam: 12.0, showAll: true };

async function load(rec) {
  if (DATA[rec]) return DATA[rec];
  const d = await (await fetch("data/" + rec + ".json")).json();
  d._list = (d.aircraft || []).filter(a => (a.meas || []).length >= 2 && (a.track || []).length >= 1)
    .sort((a, b) => (b.n || 0) - (a.n || 0));
  DATA[rec] = d; return d;
}
const nearestTrack = (track, t) => track.reduce((best, p) =>
  Math.abs(p.t - t) < Math.abs(best.t - t) ? p : best, track[0]);

// register the engine self-tests under this lab's group
for (const [name, ok] of ambiguityTests(approx)) registerSelfTest("ambiguity", name, () => ok);

export const ambiguityLab = {
  id: "ambiguity", name: "Ambiguity Cones", icon: "◎", tag: "12λ grating lobes",
  mode: "plots", section: "ANALYZE", params: {},

  async panel(ctx) {
    const d = await load(P.rec);
    const sc = d.selfcal || { D_lam: 12, baseline_az_deg: 130, offset_deg: 0, residual_rms_deg: 90 };
    if (!this._initDlam) { P.Dlam = sc.D_lam || 12; this._initDlam = true; }
    const p = clear(ctx.els.params);
    p.append(labHeader("Ambiguity Cones",
      "One 12-wavelength baseline measures a single projection of direction. A wrapped phase is consistent with a whole fan of directions — the grating lobes. The number of them is computed from the phase and baseline, not assumed. Truth lands on exactly one; phase alone can't tell you which.",
      { chips: ["real", "theory", "derived"], testGroup: "ambiguity" }));

    p.append(segmented([{ v: "dec8", label: "Dec-8" }, { v: "dec14", label: "Dec-14" }], P.rec,
      (v) => { P.rec = v; P.ac = 0; P.t = 0; this._initDlam = false; this.panel(ctx); }));

    // aircraft picker
    const opts = d._list.map((a, i) => el("option", { value: String(i), text: `${a.icao}${a.callsign ? " · " + a.callsign.trim() : ""} (${a.meas.length} meas)` }));
    const sel = el("select", { class: "sel", onchange: (e) => { P.ac = +e.target.value; P.t = 0; this.panel(ctx); } }, opts);
    sel.value = String(Math.min(P.ac, d._list.length - 1));
    p.append(el("label", { class: "lbl", text: "aircraft" }), sel);

    const a = d._list[Math.min(P.ac, d._list.length - 1)];
    p.append(slider("measurement #", { min: 0, max: a.meas.length - 1, step: 1, value: Math.min(P.t, a.meas.length - 1), fmt: (v) => `${(+v) + 1}/${a.meas.length}` },
      (v) => { P.t = v; this.update(ctx); }));
    p.append(slider("baseline D (λ)", { min: 11.0, max: 13.0, step: 0.02, value: P.Dlam, unit: "λ", fmt: (v) => (+v).toFixed(2) },
      (v) => { P.Dlam = v; this.update(ctx); }));
    p.append(segmented([{ v: true, label: "all branches" }, { v: false, label: "near truth" }], P.showAll,
      (v) => { P.showAll = v; this.update(ctx); }));
    p.append(el("button", { class: "btn sm", style: "margin-top:6px", text: "↺ self-cal baseline (" + (sc.D_lam || 12).toFixed(2) + "λ)", onclick: () => { P.Dlam = sc.D_lam || 12; this.panel(ctx); } }));
    p.append(note("Self-cal residual on this session is ±" + Math.round(sc.residual_rms_deg) + "° — even the correct branch is noisy. That residual, not the lobe spacing, is the real wall.", true));
    this.update(ctx);
  },

  update(ctx) {
    const d = DATA[P.rec]; if (!d) return;
    const sc = d.selfcal || { baseline_az_deg: 130, offset_deg: 0, residual_rms_deg: 90 };
    const psi = sc.baseline_az_deg, off = sc.offset_deg, Dlam = P.Dlam;
    const a = d._list[Math.min(P.ac, d._list.length - 1)];
    const ti = Math.min(P.t, a.meas.length - 1);
    const [tm, phi, coh] = a.meas[ti];
    const tp = nearestTrack(a.track, tm);
    const azT = tp.az, elT = tp.el, grngKm = tp.grng != null ? tp.grng : tp.rng;
    const cTrue = cOfTarget(azT, elT, psi);
    const dzM = grngKm * 1000 * Math.tan(elT * DEG);

    const branches = admissibleBranches(phi, Dlam, off);
    // index of the branch nearest the true directional cosine
    let kT = 0; for (let i = 1; i < branches.length; i++) if (Math.abs(branches[i].c - cTrue) < Math.abs(branches[kT].c - cTrue)) kT = i;
    const trueBr = branches[kT] || { c: cTrue, thetaDeg: Math.acos(Math.max(-1, Math.min(1, cTrue))) / DEG };
    const resDeg = Math.abs(wrapDeg(phaseFromC(cTrue, Dlam, off) - phi));

    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);

    // ---- main: constant-altitude loci in the local ENU plane ----
    const main = makePlot(grid, "amb-main", true); main.classList.add("tall");
    const win = Math.max(80, Math.min(260, grngKm * 1.5));   // km half-window
    const traces = [];
    const shown = P.showAll ? branches : branches.filter((_, i) => Math.abs(i - kT) <= 3);
    shown.forEach((b) => {
      const isT = b === branches[kT];
      const cur = coneCurveENU({ c: b.c, psiDeg: psi, dzM, halfWidthM: win * 1000, nPts: 140 });
      traces.push({
        x: cur.E.map(v => v / 1000), y: cur.N.map(v => v / 1000), mode: "lines", type: "scatter",
        line: { color: isT ? COL.src : COL.a, width: isT ? 3 : 1 },
        opacity: isT ? 1 : 0.28, hoverinfo: "name",
        name: isT ? `true branch (m=${b.m}, ${conicType(b.c)})` : `m=${b.m}`, showlegend: false,
      });
    });
    traces.push({ x: [0], y: [0], mode: "markers+text", type: "scatter", marker: { color: COL.good, size: 11, symbol: "diamond" }, text: ["RX"], textposition: "bottom center", textfont: { color: COL.good }, name: "receiver", showlegend: false });
    traces.push({ x: [grngKm * Math.sin(azT * DEG)], y: [grngKm * Math.cos(azT * DEG)], mode: "markers+text", type: "scatter", marker: { color: COL.src, size: 13, symbol: "star" }, text: [a.icao], textposition: "top center", textfont: { color: COL.src }, name: "true aircraft", showlegend: false });
    draw(main, traces, baseLayout(`${branches.length} admissible branches — truth sits on ONE`, {
      xaxis: { title: "East (km)", gridcolor: "#1b2836", range: [-win, win], zeroline: false },
      yaxis: { title: "North (km)", gridcolor: "#1b2836", range: [-win, win], scaleanchor: "x", scaleratio: 1, zeroline: false },
    }));

    // ---- fan: cone half-angle per branch (the dynamic count, made tangible) ----
    const fan = makePlot(grid, "amb-fan", false);
    draw(fan, [{
      x: branches.map((b, i) => i), y: branches.map(b => b.thetaDeg), type: "bar",
      marker: { color: branches.map((b) => b === branches[kT] ? COL.src : COL.mut) },
      hovertext: branches.map(b => `m=${b.m}  θ=${b.thetaDeg.toFixed(1)}°  ${conicType(b.c)}`), hoverinfo: "text",
    }], baseLayout(`cone half-angle of each of ${branches.length} branches`, {
      xaxis: { title: "branch (sorted broadside→endfire)", gridcolor: "#1b2836" },
      yaxis: { title: "θ = acos(c)  (°)", gridcolor: "#1b2836", range: [0, 180] },
    }));

    // ---- phase-can't-choose: every branch reproduces the measured phase ----
    const pp = makePlot(grid, "amb-phase", false);
    draw(pp, [
      { x: branches.map(b => b.c), y: branches.map(b => wrapDeg(phaseFromC(b.c, Dlam, off) - phi)), mode: "markers", type: "scatter", marker: { color: COL.a, size: 7 }, name: "branch phase − measured", showlegend: false },
      { x: [cTrue], y: [wrapDeg(phaseFromC(cTrue, Dlam, off) - phi)], mode: "markers", type: "scatter", marker: { color: COL.src, size: 12, symbol: "star" }, name: "truth", showlegend: false },
    ], baseLayout("every branch is phase-identical (Δφ≈0) → phase alone can't disambiguate", {
      xaxis: { title: "directional cosine c = cos θ", gridcolor: "#1b2836", range: [-1.05, 1.05] },
      yaxis: { title: "Δφ vs measured (°)", gridcolor: "#1b2836", range: [-5, 5] },
    }));

    // ---- metrics ----
    const types = [...new Set(branches.map(b => conicType(b.c)))].join(", ");
    res.append(h("Dynamic ambiguity"));
    res.append(metric("admissible branches", String(branches.length), { sub: `at D=${Dlam.toFixed(2)}λ — not a fixed 24`, cls: "big" }));
    const row = el("div", { class: "metric-row" });
    row.append(metric("measured φ", phi.toFixed(1) + "°", { sub: "REAL · coh " + coh.toFixed(2) }));
    row.append(metric("true-branch θ", trueBr.thetaDeg.toFixed(1) + "°", { sub: "m=" + trueBr.m }));
    row.append(metric("phase residual", "±" + resDeg.toFixed(0) + "°", { sub: "truth vs model", cls: resDeg > 45 ? "bad" : "" }));
    res.append(row);
    res.append(kvRow("conic types present", types));
    res.append(kvRow("baseline azimuth", psi.toFixed(0) + "° · offset " + off.toFixed(1) + "°"));
    res.append(expl("Why this matters",
      "The branch count is computed from the measured phase and the baseline length — slide D and watch it change between 23 and 24 near 11.94λ. Every branch reproduces the measured phase to ~0°, so a single baseline can never choose among them from phase alone (correction C-SCI-1/2). Resolving the tie needs a second non-collinear baseline, kinematics, or amplitude — none free on this hardware."));
    res.append(note("Loci are the THEORY surfaces (constant-altitude intersections of each cone). The star is the ADS-B-reported position used only as ground truth, never to compute the branches.", false));
  },
};

function kvRow(k, v) { return el("div", { class: "kv" }, [el("span", { class: "k", text: k, style: "margin-right:8px" }), el("span", { class: "v", text: v })]); }
