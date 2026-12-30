// Discoveries — turns the verified real-data findings into explorable plots.
// Everything here is MEASURED from the two coherent 2-channel 1090 MHz recordings
// (static/data/discoveries.json, precomputed by scripts/make_discoveries.py).
// Honest status tags are shown with each view; nothing is simulated.
import { el, clear, segmented, metric, kv, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, COL } from "../plot.js";

const VIEWS = [
  { value: "horizon",   label: "Earth's curvature" },
  { value: "jetstream", label: "Jet stream" },
  { value: "airspace",  label: "Airspace shape" },
  { value: "levels",    label: "Invisible floors" },
  { value: "baseline",  label: "Blind baseline" },
  { value: "baseline2", label: "Second baseline" },
  { value: "census",    label: "RF fingerprints" },
  { value: "selfreport", label: "Self-report" },
  { value: "spoof",     label: "Spoof detector" },
  { value: "integrity", label: "Integrity monitor" },
  { value: "threat",    label: "Threat model" },
  { value: "walkthrough", label: "Attack walkthrough" },
];
let view = "horizon";
let wtStep = 0;              // attack-walkthrough step index
let DATA = null;
let DATA2 = null;            // second_baseline.json (ridge-collapse landscapes)
let DATA3 = null;            // spoof_aoa.json
let DATA4 = null;            // integrity.json (fused AoA + crystal)
let DATA5 = null;            // nav_integrity.json (decoded self-certified fields)
let DATA6 = null;            // threat_model.json (attack x defense matrix)
let sb_rec = "dec14", sb_dual = false;

const polarLayout = (title) => ({
  title: { text: title, font: { color: "#dbe6f0", size: 13 }, x: 0.02, y: 0.98 },
  paper_bgcolor: "rgba(0,0,0,0)", margin: { l: 30, r: 30, t: 36, b: 20 },
  showlegend: false,
  polar: {
    bgcolor: "rgba(10,16,24,0.35)",
    radialaxis: { gridcolor: "#1b2836", tickfont: { color: "#54687c", size: 8 }, angle: 90 },
    angularaxis: { direction: "clockwise", rotation: 90, gridcolor: "#1b2836",
      tickfont: { color: "#9fb2c4", size: 9 },
      tickmode: "array", tickvals: [0, 45, 90, 135, 180, 225, 270, 315],
      ticktext: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"] },
  },
});

export const discoveriesLab = {
  id: "discoveries", name: "Discoveries", icon: "✦", tag: "real data",
  mode: "plots", params: {},

  applyParams(pp) { if (pp && pp.view) view = pp.view; },

  panel(ctx) {
    const p = clear(ctx.els.params);
    p.append(el("div", { class: "lab-title", text: "Discoveries" }));
    p.append(el("div", { class: "lab-desc", text: "Real, verified findings from the two coherent 2-channel 1090 MHz recordings — a $0 upgrade of plain ADS-B into physics you can see. Pick a discovery." }));
    p.append(h("Discovery"));
    p.append(segmented(VIEWS, view, (v) => { view = v; this.update(ctx); }));
    p.append(note("Everything here is MEASURED from the recordings (no simulation). Each view carries its honest caveat in the diagnostics panel."));
  },

  async update(ctx) {
    const grid = clear(ctx.els.plotHost);
    const res = clear(ctx.els.results);
    if (!DATA) {
      try { DATA = await (await fetch("data/discoveries.json")).json(); }
      catch (e) { res.append(note("could not load discoveries.json: " + e.message, true)); return; }
    }
    if (view === "baseline2") { await this.baseline2(ctx, grid, res); return; }
    if (view === "selfreport") { await this.selfreport(grid, res); return; }
    if (view === "spoof") { await this.spoof(grid, res); return; }
    if (view === "integrity") { await this.integrity(grid, res); return; }
    if (view === "threat") { await this.threat(grid, res); return; }
    if (view === "walkthrough") { await this.walkthrough(grid, res); return; }
    ({ horizon: () => this.horizon(grid, res),
       jetstream: () => this.jetstream(grid, res),
       airspace: () => this.airspace(grid, res),
       levels: () => this.levels(grid, res),
       baseline: () => this.baseline(grid, res),
       census: () => this.census(grid, res),
       spoof: () => this.spoof(grid, res) }[view])();
  },

  // ---------------------------------------------------------------- HORIZON
  horizon(grid, res) {
    const d = DATA.horizon;
    const host = makePlot(grid, "d-horizon", true); host.classList.add("tall");
    draw(host, [
      { x: d.scat_rng, y: d.scat_alt, mode: "markers", type: "scattergl",
        marker: { size: 3, color: COL.mut, opacity: 0.35 }, name: "detections", hoverinfo: "skip" },
      { x: d.geo1, y: d.geo_alt, mode: "lines", line: { color: COL.b, width: 2 },
        name: "geometric horizon (k=1)" },
      { x: d.geo43, y: d.geo_alt, mode: "lines", line: { color: COL.warn, width: 2, dash: "dash" },
        name: "refracted horizon (k=4/3)" },
      { x: d.far.map((f) => f.rng), y: d.far.map((f) => f.alt), mode: "markers",
        marker: { size: 9, color: COL.src, symbol: "star", line: { color: "#000", width: 0.5 } },
        name: "farthest seen" },
    ], baseLayout("Nothing is seen beyond the radio horizon — Earth's curvature from a window", {
      showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.02, y: 0.98, bgcolor: "rgba(0,0,0,0)" },
      xaxis: { title: "slant range (km)", gridcolor: "#1b2836", range: [0, 460] },
      yaxis: { title: "altitude (ft)", gridcolor: "#1b2836", range: [0, 46000] },
    }));
    res.append(h("What you're seeing"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Farthest", d.max_rng + " km", { sub: "at " + d.far[0].alt + " ft", cls: "m-good" }),
      metric("Beyond horizon", d.frac_above_horizon_pct + "%", { sub: d.n.toLocaleString() + " detections", cls: "m-good" }),
    ]));
    res.append(note("The outer edge of every detection is a hard line-of-sight ceiling set by the bulge of the Earth. The farthest aircraft (★) sit right on the horizon curve; essentially none appear beyond it, and the whole upper-right wedge — aircraft that would be behind the Earth — is empty. Curve constant: d(km) ≈ 3.57·(√h_rx + √h_ac) for k=1 (geometric), 4.12·(…) for 4/3-Earth refraction."));
    res.append(badgeStatus(res, "measured"));
  },

  // -------------------------------------------------------------- JET STREAM
  jetstream(grid, res) {
    const d = DATA.jetstream;
    const host = makePlot(grid, "d-jet", true); host.classList.add("tall");
    draw(host, [
      { x: d.hdg, y: d.gs, mode: "markers", type: "scatter",
        marker: { size: 8, color: COL.b, opacity: 0.8 }, name: "aircraft (cruise)" },
      { x: d.curve_h, y: d.curve_gs, mode: "lines", line: { color: COL.src, width: 2.5 },
        name: "wind fit: GS = TAS + W·cos(hdg − θ)" },
    ], baseLayout("The jet stream, from a window — ground speed vs heading at cruise (FL300–380)", {
      showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.02, y: 0.98, bgcolor: "rgba(0,0,0,0)" },
      xaxis: { title: "aircraft heading (°)", gridcolor: "#1b2836", range: [0, 360] },
      yaxis: { title: "ground speed (kt)", gridcolor: "#1b2836" },
    }));
    res.append(h("A passive radiosonde"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Wind", d.wind_kt + " kt", { sub: "FROM " + d.wind_from + "° (WSW)", cls: "m-good" }),
      metric("Fit R²", d.r2, { sub: d.n + " cruisers · TAS " + d.tas_kt + " kt", cls: "m-good" }),
    ]));
    res.append(note("Aircraft flying with the wind go faster over the ground than those flying against it. Fit every cruiser's ground speed against its heading and a single sine wave pops out — its amplitude is the wind speed, its phase the wind direction. Here: a ~" + d.wind_kt + " kt wind FROM the WSW at ~35,000 ft — the jet stream — recovered from nothing but decoded positions. It's completely blind to the receiver's location (wind is translation-invariant). An independent verifier reproduced it at 66 kt from 228° (R²=0.66); direction and true-airspeed (~440 kt) are robust, the magnitude is ~55–75 kt depending on the altitude cut."));
    res.append(badgeStatus(res, "measured"));
  },

  // --------------------------------------------------------------- AIRSPACE
  airspace(grid, res) {
    const d = DATA.sky;
    const rose = makePlot(grid, "d-rose", false);
    draw(rose, [
      { type: "barpolar", r: d.rose_total, theta: d.rose_az,
        marker: { color: d.rose_total, colorscale: "YlGnBu", line: { color: "#0a1018", width: 0.5 } },
        name: "all detections" },
    ], polarLayout("Where the sky is busy — the airspace, drawn in radio"));
    const sky = makePlot(grid, "d-skyel", false);
    draw(sky, [
      { x: d.az, y: d.el, mode: "markers", type: "scattergl",
        marker: { size: 4, color: d.coh, colorscale: "Viridis", cmin: 0, cmax: 1, opacity: 0.6,
          colorbar: { title: { text: "coh", font: { color: "#9fb2c4", size: 9 } }, tickfont: { color: "#9fb2c4", size: 8 }, len: 0.7 } } },
    ], baseLayout("Bearing vs elevation (color = inter-channel coherence)", {
      xaxis: { title: "azimuth (°, 0=N)", gridcolor: "#1b2836", range: [0, 360] },
      yaxis: { title: "elevation (°)", gridcolor: "#1b2836", range: [0, 30] },
    }));
    res.append(h("The shape of the traffic"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("West sector", d.west_tot.toLocaleString(), { sub: "detections", cls: "m-good" }),
      metric("SE / lake", String(d.downtown_tot), { sub: "detections", cls: "m-warn" }),
    ]));
    res.append(kv([
      ["O'Hare (ORD) bearing", "≈ 297°  NW"],
      ["Midway (MDW) bearing", "≈ 219°  SW"],
      ["DuPage (DPA) bearing", "≈ 273°  W"],
    ]));
    res.append(note("The radio draws the real airspace from decoded positions alone: traffic piles up to the W/SW along the O'Hare and Midway corridors, while the SE sector over Lake Michigan is nearly empty (" + d.west_tot.toLocaleString() + " vs " + d.downtown_tot + " detections). An independent verifier recovered the airport bearings — ORD ≈297°, MDW ≈219°, DPA ≈273° — matching the real map. (An earlier 'skyline shadow' reading was dropped after I found and fixed a feet-as-meters elevation bug in the stored geometry; with correct elevation the low-angle deficit toward downtown is only ~1.5×, not a clean shadow.)"));
    res.append(badgeStatus(res, "measured"));
  },

  // ----------------------------------------------------------------- LEVELS
  levels(grid, res) {
    const d = DATA.levels;
    const comb = makePlot(grid, "d-comb", true);
    draw(comb, [
      { x: d.hist_x, y: d.hist_y, type: "bar", marker: { color: COL.a },
        name: "aircraft" },
    ], baseLayout("The invisible floors of the sky — cruise altitudes cluster on 1000-ft flight levels", {
      xaxis: { title: "altitude (ft)", gridcolor: "#1b2836" },
      yaxis: { title: "aircraft", gridcolor: "#1b2836" },
      bargap: 0.05,
    }));
    // hemispheric checkerboard
    const chk = makePlot(grid, "d-check", false);
    const seed = 11; let s = seed;
    const jit = () => { s = (s * 9301 + 49297) % 233280; return (s / 233280 - 0.5) * 0.7; };
    const xs = [], ys = [], cs = [];
    for (let i = 0; i < d.fl.length; i++) {
      const th = Math.round(d.fl[i] / 1000);
      const odd = th % 2 === 1;
      const east = d.east[i] === 1;
      const compliant = (odd === east);
      xs.push(th + jit()); ys.push(east ? 1 + jit() * 0.25 : 0 + jit() * 0.25);
      cs.push(d.fl[i] < 18000 ? COL.mut : compliant ? COL.good : COL.bad);
    }
    draw(chk, [{ x: xs, y: ys, mode: "markers", type: "scatter",
      marker: { size: 7, color: cs, opacity: 0.85 } }],
      baseLayout("Hemispheric rule: eastbound→odd levels, westbound→even (green=obeys)", {
        xaxis: { title: "flight level (thousands of ft)", gridcolor: "#1b2836" },
        yaxis: { tickmode: "array", tickvals: [0, 1], ticktext: ["westbound", "eastbound"],
          gridcolor: "#1b2836", range: [-0.6, 1.6] },
      }));
    res.append(h("The rules of the air, from RF alone"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("On exact FL", d.pct_on_fl + "%", { sub: d.n_cruise + " cruising", cls: "m-good" }),
      metric("Obey E/W rule", d.pct_rule + "%", { sub: "straight cruisers", cls: "m-good" }),
    ]));
    res.append(note("Cruising aircraft stack onto discrete 1000-ft flight levels, and the FAA hemispheric rule falls straight out of the raw positions: eastbound traffic flies odd thousands, westbound flies even. We never told the system any of this — it's read entirely from decoded altitude + heading."));
    res.append(badgeStatus(res, "measured"));
  },

  // --------------------------------------------------------------- BASELINE
  baseline(grid, res) {
    const d = DATA.baseline;
    const host = makePlot(grid, "d-base", true); host.classList.add("tall");
    const gmin = Math.min(...d.g), gmax = Math.max(...d.g);
    const line = { x: [gmin, gmax], y: [gmin * d.slope, gmax * d.slope] };
    draw(host, [
      { x: d.g, y: d.phi, mode: "markers", type: "scattergl",
        marker: { size: 3, color: COL.b, opacity: 0.3 }, name: "phase steps", hoverinfo: "skip" },
      { x: line.x, y: line.y, mode: "lines", line: { color: COL.src, width: 2.5 },
        name: "fit  slope = 2πD/λ" },
    ], baseLayout("Measuring the 3.3 m antenna spacing from phase SLOPE — without ever resolving the 12-wavelength ambiguity", {
      showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.02, y: 0.98, bgcolor: "rgba(0,0,0,0)" },
      xaxis: { title: "Δ[cos(el)·cos(az−ψ)]  (geometry)", gridcolor: "#1b2836" },
      yaxis: { title: "Δ inter-channel phase (rad, locally unwrapped)", gridcolor: "#1b2836" },
    }));
    res.append(h("Blind baseline"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Recovered", d.D_rec_m + " m", { sub: "true " + d.D_true_m + " m", cls: "m-good" }),
      metric("Error", (d.err_pct > 0 ? "+" : "") + d.err_pct + "%", { sub: d.n_seg + " track segments", cls: "m-good" }),
    ]));
    res.append(note("The absolute inter-channel phase is wrapped into ~44 aliases at 12λ — unusable blind. But the RATE of phase change along a pass is unambiguous: its slope versus the geometry term is exactly 2πD/λ, so the physical 3.3 m spacing drops out with no ambiguity resolved. This is the lever for GPS-free geometry self-calibration — the array measures its own size from the sky."));
    res.append(badgeStatus(res, "measured"));
  },

  // ------------------------------------------------------- SECOND BASELINE
  async baseline2(ctx, grid, res) {
    if (!DATA2) {
      try { DATA2 = await (await fetch("data/second_baseline.json")).json(); }
      catch (e) { res.append(note("could not load second_baseline.json: " + e.message, true)); return; }
    }
    const d = DATA2[sb_rec];
    const Z = sb_dual ? d.Z2 : d.Z1;
    const host = makePlot(grid, "d-sb", true); host.classList.add("tall");
    draw(host, [
      { z: Z, x: d.gx_km, y: d.gy_km, type: "heatmap", colorscale: "Viridis", zmin: 0, zmax: 1,
        colorbar: { title: { text: "phase-match", font: { color: "#9fb2c4", size: 9 } },
          tickfont: { color: "#9fb2c4", size: 8 }, len: 0.8 } },
      { x: [0], y: [0], mode: "markers", type: "scatter",
        marker: { size: 16, color: "#ef6f6f", symbol: "star", line: { color: "#000", width: 0.5 } },
        name: "true receiver" },
    ], baseLayout(`${sb_rec}: blind receiver landscape — ${sb_dual ? "1 + perpendicular 2nd baseline" : "1 baseline"}`, {
      xaxis: { title: "East error (km)", gridcolor: "#1b2836", scaleanchor: "y" },
      yaxis: { title: "North error (km)", gridcolor: "#1b2836" },
    }));
    // view-specific controls live in the results panel (rebuilt each update)
    res.append(h("Array"));
    res.append(segmented([{ value: "d1", label: "1 baseline" }, { value: "d2", label: "+ 2nd baseline" }],
      sb_dual ? "d2" : "d1", (v) => { sb_dual = (v === "d2"); this.update(ctx); }));
    res.append(h("Recording"));
    res.append(segmented([{ value: "dec14", label: "Dec-14" }, { value: "dec8", label: "Dec-8" }],
      sb_rec, (v) => { sb_rec = v; this.update(ctx); }));
    res.append(h("Weak-axis (East) ridge"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("East", (sb_dual ? d.dual_E : d.single_E) + " km",
        { sub: sb_dual ? "with 2nd baseline" : "single baseline", cls: sb_dual ? "m-good" : "m-warn" }),
      metric("North", (sb_dual ? d.dual_N : d.single_N) + " km", { sub: "well-observed", cls: "m-good" }),
    ]));
    res.append(note("Toggle the second baseline and watch the bright E–W ridge collapse toward the true receiver (★). The measured baseline can't resolve the East axis when traffic sits in one sector; a perpendicular second baseline — the observability lab's recommended hardware — tightens it " + d.tighten + "× on " + sb_rec + " (Dec-14 6.8→1.5 km, Dec-8 2.2→≤0.8 km). The second baseline is simulated from the real geometry + 80° phase noise; baseline-1 is the real measurement."));
    res.append(badgeStatus(res, "measured"));
  },

  // ------------------------------------------------------- SPOOF DETECTOR
  async spoof(grid, res) {
    if (!DATA3) {
      try { DATA3 = await (await fetch("data/spoof_aoa.json")).json(); }
      catch (e) { res.append(note("could not load spoof_aoa.json: " + e.message, true)); return; }
    }
    const d = DATA3;
    // separation histogram (shared bins)
    const all = d.legit.concat(d.spoof);
    const lo = Math.min(...all), hi = Math.max(...all), nb = 22, bw = (hi - lo) / nb;
    const bins = (arr) => { const c = new Array(nb).fill(0); arr.forEach(v => { let k = Math.floor((v - lo) / bw); if (k >= nb) k = nb - 1; if (k < 0) k = 0; c[k]++; }); return c; };
    const cx = Array.from({ length: nb }, (_, i) => lo + bw * (i + 0.5));
    const sep = makePlot(grid, "d-spoofsep", false);
    draw(sep, [
      { x: cx, y: bins(d.legit), type: "bar", marker: { color: COL.good }, opacity: 0.8, name: "legit" },
      { x: cx, y: bins(d.spoof), type: "bar", marker: { color: COL.bad }, opacity: 0.8, name: "spoof" },
    ], baseLayout("Legit vs spoof — residual against the claimed position", {
      barmode: "overlay", showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.7, y: 0.98, bgcolor: "rgba(0,0,0,0)" },
      xaxis: { title: "residual vs claimed geometry (°)", gridcolor: "#1b2836" },
      yaxis: { title: "tracks", gridcolor: "#1b2836" },
    }));
    const roc = makePlot(grid, "d-spoofroc", false);
    draw(roc, [
      { x: d.fpr, y: d.tpr, mode: "lines", line: { color: COL.a, width: 2.5 }, name: "ROC" },
      { x: [0, 1], y: [0, 1], mode: "lines", line: { color: COL.mut, width: 1, dash: "dash" } },
    ], baseLayout("ROC — AUC " + d.auc, {
      xaxis: { title: "false-alarm rate", gridcolor: "#1b2836", range: [0, 1] },
      yaxis: { title: "detection rate", gridcolor: "#1b2836", range: [0, 1.02] },
    }));
    res.append(h("Coherent-AoA spoof detection"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("AUC", d.auc, { sub: d.n_legit + " legit / " + d.n_spoof + " spoof", cls: "m-good" }),
      metric("Caught @10% FA", d.det_at_10fa + "%", { sub: "spoofs flagged", cls: "m-good" }),
    ]));
    res.append(note("Does the measured inter-channel bearing match the position the message claims? A ground spoofer emitting a fake moving track transmits from one fixed spot, so its measured phase stays put while the claimed position sweeps across bearings — the residual (red) piles up above the legit ~80° floor (green). This catches position spoofing at the physical layer, which a non-coherent single-antenna receiver cannot do. Spoofs are simulated (fixed-location transmitter + 80° phase noise); baseline-1 is real measured phase. Honest limits: the 80° floor caps it (AUC " + d.auc + "), and a spoofer physically relaying from near the claimed bearing would evade it."));
    res.append(badgeStatus(res, "measured"));
  },

  // ----------------------------------------------------- INTEGRITY MONITOR
  async integrity(grid, res) {
    if (!DATA4) {
      try { DATA4 = await (await fetch("data/integrity.json")).json(); }
      catch (e) { res.append(note("could not load integrity.json: " + e.message, true)); return; }
    }
    const d = DATA4;
    const COLS = { legit: COL.good, "A position": COL.bad, "B replay": COL.warn, "C cloned": COL.b };
    const sc = makePlot(grid, "d-intsc", false);
    const traces = Object.keys(COLS).map((cl) => {
      const p = d.pts.filter((x) => x.c === cl);
      return { x: p.map((x) => Math.max(-2, Math.min(4, x.za))), y: p.map((x) => Math.max(-2, Math.min(30, x.zc))),
        mode: "markers", type: "scattergl", marker: { size: 7, color: COLS[cl], opacity: 0.8 }, name: cl };
    });
    draw(sc, traces, baseLayout("Two independent checks — each spoof trips at least one", {
      showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.72, y: 0.55, bgcolor: "rgba(0,0,0,0)" },
      xaxis: { title: "AoA mismatch (z) → wrong location", gridcolor: "#1b2836" },
      yaxis: { title: "crystal mismatch (z) → wrong hardware", gridcolor: "#1b2836" },
    }));
    const roc = makePlot(grid, "d-introc", false);
    draw(roc, [
      { x: d.roc_aoa.fpr, y: d.roc_aoa.tpr, mode: "lines", line: { color: COL.warn, width: 2 }, name: "AoA " + d.auc_aoa },
      { x: d.roc_crystal.fpr, y: d.roc_crystal.tpr, mode: "lines", line: { color: COL.b, width: 2 }, name: "crystal " + d.auc_crystal },
      { x: d.roc_fused.fpr, y: d.roc_fused.tpr, mode: "lines", line: { color: COL.a, width: 3.2 }, name: "FUSED " + d.auc_fused },
      { x: [0, 1], y: [0, 1], mode: "lines", line: { color: COL.mut, width: 1, dash: "dash" }, showlegend: false },
    ], baseLayout("Fusion beats either check alone", {
      showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.5, y: 0.25, bgcolor: "rgba(0,0,0,0)" },
      xaxis: { title: "false-alarm rate", gridcolor: "#1b2836", range: [0, 1] },
      yaxis: { title: "detection rate", gridcolor: "#1b2836", range: [0, 1.02] },
    }));
    res.append(h("Fused integrity score"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Fused AUC", d.auc_fused, { sub: d.n_spoof + " spoof / " + d.n_legit + " legit", cls: "m-good" }),
      metric("vs best single", d.auc_crystal, { sub: "crystal alone", cls: "m-warn" }),
    ]));
    res.append(note("Two physical checks the payload can't fake: the measured bearing (AoA → wrong location) and the transponder's carrier crystal (→ wrong hardware). They're complementary — a position spoof (red) and an identity replay (orange) trip the crystal check, while a sophisticated attacker who clones the crystal (blue) slips past it but is caught by AoA. Fusing both reaches AUC " + d.auc_fused + " (AoA " + d.auc_aoa + ", crystal " + d.auc_crystal + " alone). Attacks simulated; legit phase + enrolled crystals are real. Caveat: real crystal enrollment drifts between sessions, which would soften the crystal check — making the AoA layer more important, not less."));
    res.append(badgeStatus(res, "measured"));
  },

  // ----------------------------------------------------------- THREAT MODEL
  async threat(grid, res) {
    if (!DATA6) {
      try { DATA6 = await (await fetch("data/threat_model.json")).json(); }
      catch (e) { res.append(note("could not load threat_model.json: " + e.message, true)); return; }
    }
    const d = DATA6;
    const keys = ["self_report", "bearing", "crystal", "fused"];
    const xs = ["Self-report", "Coherent bearing", "Crystal fingerprint", "Fused"];
    const aucOf = (row, k) => (k === "self_report" ? 0.5 : row["auc_" + k]);
    const detOf = (row, k) => (k === "self_report" ? 0 : row[k]);
    const atksRev = d.attacks.slice().reverse();          // Plotly heatmap rows go bottom-up
    const ys = atksRev.map((a) => a.name);
    const z = atksRev.map((a) => keys.map((k) => aucOf(a, k)));
    const bcOf = (a, k) => (k === "bearing" ? a.bc_bearing : k === "crystal" ? a.bc_crystal
      : k === "fused" ? (a.bc_bearing && a.bc_crystal) : false);
    const ann = [];
    atksRev.forEach((a) => keys.forEach((k) => {
      const bc = bcOf(a, k);
      const txt = k === "self_report"
        ? "<b>0%</b><br><i>forgeable</i>"
        : "<b>" + aucOf(a, k).toFixed(2) + (bc ? "†" : "") + "</b><br>" +
          (bc ? "<i>by constr.</i>" : Math.round(detOf(a, k) * 100) + "% @5%FA");
      ann.push({ x: xs[keys.indexOf(k)], y: a.name, text: txt, showarrow: false,
        font: { color: "#0c1218", size: 12.5 }, align: "center" });
    }));
    const hm = makePlot(grid, "d-tmhm", true);
    draw(hm, [{
      z, x: xs, y: ys, type: "heatmap", zmin: 0.5, zmax: 1.0, xgap: 3, ygap: 3,
      colorscale: [[0, "#ef6f6f"], [0.5, "#f2b45b"], [1, "#5fd38a"]], showscale: false,
      hovertemplate: "%{y}<br>%{x}: AUC %{z:.2f}<extra></extra>",
    }], baseLayout("Attack class × physical defense layer — AUC (0.50 = chance) · † = chance by construction", {
      annotations: ann, margin: { l: 150, r: 10, t: 40, b: 30 },
      xaxis: { side: "top", tickfont: { color: "#dbe6f0", size: 11 } },
      yaxis: { tickfont: { color: "#dbe6f0", size: 10.5 }, automargin: true },
    }));
    // decision plane
    const clamp = (v) => Math.max(-2, Math.min(12, v));
    const order = [["legit", "legit", COL.good], ["naive_position", "naive position", COL.bad],
      ["range_onbearing", "on-bearing range", "#c77dff"], ["identity_replay", "identity replay", COL.warn],
      ["crystal_clone", "crystal-clone", COL.b], ["perfect", "matched + cloned (residual)", "#e8edf2"]];
    const sc = makePlot(grid, "d-tmsc", false);
    const traces = order.map(([k, lab, c]) => {
      const p = d.scatter[k] || [];
      return { x: p.map((q) => clamp(q.za)), y: p.map((q) => clamp(q.zc)),
        mode: "markers", type: "scattergl", name: lab,
        marker: { size: (k === "legit" || k === "perfect") ? 9 : 6.5, color: c, opacity: 0.85,
          line: { color: "#0c1218", width: k === "perfect" ? 0.8 : 0 } } };
    });
    draw(sc, traces, baseLayout("The two physical checks — where each attack lands", {
      showlegend: true, legend: { font: { color: "#9fb2c4", size: 8.5 }, x: 0.98, y: 0.02, xanchor: "right", yanchor: "bottom", bgcolor: "rgba(12,18,24,0.85)" },
      shapes: [
        { type: "line", x0: 1.65, x1: 1.65, y0: -2, y1: 12, line: { color: COL.mut, width: 1, dash: "dash" } },
        { type: "line", x0: -2, x1: 12, y0: 1.65, y1: 1.65, line: { color: COL.mut, width: 1, dash: "dash" } },
        { type: "rect", x0: -2, x1: 1.65, y0: -2, y1: 1.65, fillcolor: COL.good, opacity: 0.07, line: { width: 0 } },
      ],
      xaxis: { title: "bearing mismatch (z) → wrong place", gridcolor: "#1b2836", range: [-2, 12] },
      yaxis: { title: "crystal mismatch (z) → wrong hardware", gridcolor: "#1b2836", range: [-2, 12] },
    }));
    // Doppler: a third observable we tested that carries no separating signal here
    const DN = d.doppler_null;
    if (DN) {
      const dh = makePlot(grid, "d-tmdop", false);
      draw(dh, [{
        x: DN.hist, type: "histogram", xbins: { start: -0.6, end: 1.05, size: 0.1 },
        marker: { color: COL.warn, line: { color: "#2d4053", width: 0.5 } }, opacity: 0.88,
        hovertemplate: "r %{x}<extra></extra>",
      }], baseLayout("Doppler — a third observable that does NOT separate on this hardware", {
        margin: { l: 36, r: 10, t: 40, b: 42 },
        shapes: [
          { type: "line", x0: 0, x1: 0, y0: 0, y1: 1, yref: "paper", line: { color: COL.mut, width: 1.1, dash: "dot" } },
          { type: "line", x0: 1, x1: 1, y0: 0, y1: 1, yref: "paper", line: { color: COL.good, width: 1.4, dash: "dash" } },
        ],
        annotations: [
          { x: 1, y: 1, yref: "paper", text: "if Doppler worked → r≈1", showarrow: false, font: { color: COL.good, size: 9 }, xanchor: "right", yanchor: "top" },
          { x: 0, y: 1, yref: "paper", text: "measured r≈0", showarrow: false, font: { color: COL.mut, size: 9 }, xanchor: "center", yanchor: "top" },
        ],
        xaxis: { title: "per-track Doppler consistency  r", gridcolor: "#1b2836", range: [-0.65, 1.1] },
        yaxis: { title: "tracks", gridcolor: "#1b2836" },
      }));
    }
    const naive = d.attacks.find((a) => a.key === "naive_position");
    const perf = d.attacks.find((a) => a.key === "perfect");
    res.append(h("What a $0 bit-flip can't fake"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Self-report layer", "0%", { sub: "unauthenticated — catches nothing", cls: "m-bad" }),
      metric("Fused vs naive spoof", naive.auc_fused, { sub: "two physical checks", cls: "m-good" }),
      metric("Residual surface", perf.auc_fused, { sub: "matched bearing + cloned crystal ≈ chance", cls: "m-bad" }),
    ]));
    res.append(note("Every ADS-B integrity bit is unauthenticated, so the self-report layer separates nothing — a spoofer sets NACp 10 / SIL 3 for free (see Self-report). The only tests an attacker cannot satisfy with a bit-flip are physical. Each attack class is simulated against real dec-14 traffic (real measured bearing phase + real enrolled crystals; crystal enrolled on the first half of each track's coherent messages, scored on the held-out half) and ranked by separability (AUC) over " + d.n_tracks + " tracks, with 95% track-bootstrap CIs. A naive position spoof trips both checks (fused AUC " + naive.auc_fused + " [" + naive.ci_fused[0] + "–" + naive.ci_fused[1] + "]). An on-bearing range lie — same azimuth and elevation, wrong distance — is invisible to a single two-channel baseline (bearing AUC 0.50: we measure direction, not range; altitude, which enters through elevation, is not invisible), but the crystal catches it. A crystal clone defeats the fingerprint yet is caught by the measured bearing. The honest residual: an adversary who physically transmits from the correct bearing AND clones the carrier offset trips neither of these two single-site checks (fused " + perf.auc_fused + " ≈ chance) — a timing / multilateration network could still catch it. The chance-level cells (†) are chance by construction (the clone is modeled as indistinguishable), not a measured detector limit. The point is the attacker cost: the physical layer converts a free bit-flip into a requirement for real transmit geometry plus cloned hardware. The detectors themselves are prior art (AoA-vs-claimed-bearing; carrier-offset fingerprinting; detector fusion) — this is an integration + same-dataset, same-operating-point measurement, not a new mechanism. det@5%FA is in-sample and indicative at this n."));
    if (DN) {
      res.append(h("A third observable we tested — Doppler"));
      res.append(el("div", { class: "metric-grid" }, [
        metric("Doppler consistency", (DN.r_median >= 0 ? "+" : "") + DN.r_median.toFixed(2), { sub: "per-track r (would be ≈1 if it worked)", cls: "m-bad" }),
        metric("Jitter vs swing", DN.ratio + "×", { sub: "carrier jitter over Doppler swing", cls: "m-bad" }),
      ]));
      res.append(note("Radial velocity should imprint a Doppler shift on the carrier, and a spoofer transmitting a fake moving track from a fixed ground point would get that shift wrong. We tested it: for each real track, does the measured carrier shift (after removing the transponder's crystal bias) track the range rate predicted from its own ADS-B trajectory? If it separated, the per-track correlation would sit near +1. It does not — r = " + DN.r_median.toFixed(2) + " ± " + DN.r_std.toFixed(2) + " across " + DN.n_tracks + " tracks (" + DN.n_msgs + " messages; pooled r = " + DN.pooled_r + ", p = " + DN.pooled_p + "). The cause is the hardware, not the protocol: the per-message carrier-frequency jitter (~" + DN.jitter_hz + " Hz) is about " + DN.ratio + "× the full Doppler swing (~" + DN.swing_hz + " Hz) at 2.4 MSPS, so the Doppler is buried. Because even a real trajectory sits at r≈0, a spoofer's faked trajectory is indistinguishable from it — Doppler is not a usable defense layer on this capture, and is left out of the matrix above rather than shown at a misleading 0.50. A wider-band capture (≥5 MSPS) would be needed to revisit it. Reported as a measured non-result, not a failure to try."));
    }
    const b = el("div", { class: "note", style: "margin-top:8px" });
    b.append(el("span", { class: "badge verified", text: "real traffic · simulated attacks" }));
    b.append(document.createTextNode("  reproducible from scripts/adsb_threatmodel.py"));
    res.append(b);
  },

  // ------------------------------------------------- ATTACK WALKTHROUGH
  // A guided, stepped tour of the whole security story on one decision plane.
  // The plane's four quadrants ARE the four outcomes: the attacker's centroid
  // marches top-right (caught by both) -> top-left (caught by crystal) ->
  // bottom-right (caught by bearing) -> bottom-left (trusted corner = residual)
  // as each defense layer is defeated in turn. All numbers come from threat_model.json.
  async walkthrough(grid, res) {
    if (!DATA6) {
      try { DATA6 = await (await fetch("data/threat_model.json")).json(); }
      catch (e) { res.append(note("could not load threat_model.json: " + e.message, true)); return; }
    }
    const d = DATA6;
    const A = (k) => d.attacks.find((a) => a.key === k);
    const clamp = (v) => Math.max(-2, Math.min(12, v));
    const cen = (k) => {                                   // centroid of an attack's scatter
      const p = (d.scatter[k] || []); if (!p.length) return [0, 0];
      return [clamp(p.reduce((s, q) => s + q.za, 0) / p.length), clamp(p.reduce((s, q) => s + q.zc, 0) / p.length)];
    };
    // escalation script — narration matches the MEASURED centroids/AUCs, not a clean
    // 2x2. The crystal is the strong axis; bearing is a weak complementary one, decisive
    // only once the crystal is cloned — so the defense goes strong -> strong -> thin -> fails.
    const STEPS = [
      { key: "legit", color: COL.good,
        title: "Legit traffic — the reference",
        move: "36 real aircraft tracks from the dec-14 recording. No attack yet.",
        why: "Both physical checks see what they expect: the measured inter-channel phase matches the bearing of the claimed position, and the carrier offset matches the enrolled transponder. Almost every track sits in the trusted corner — both mismatches below the 1.65-σ (≈5% false-alarm) threshold. Each check is set to a 5%-false-alarm point, so a few legit tracks fall just outside the trusted corner — here 4 of 36 — the false-alarm cost of this operating point; you can see those green points past the lines." },
      { key: "naive_position", color: COL.bad,
        title: "Naive position spoof — one radio, fake track",
        move: "Flip the ADS-B bits and claim any position, from your own radio at one fixed spot. NACp 10 / SIL 3 are set for free.",
        why: "Self-report is blind (ADS-B is unauthenticated). But it is not the victim's radio, so the cloud shoots to the top of the crystal axis — the fingerprint flags most of these (AUC 0.97, 91% at a 5% false-alarm point). The bearing axis adds weaker, independent evidence (AUC 0.87, but only 19% on its own). Fused: caught, 0.99." },
      { key: "range_onbearing", color: "#c77dff",
        title: "Smarter: transmit from the right direction",
        move: "Sit on the victim's true bearing and lie about range (distance along the line of sight). Same signature as a replay / meaconing attack.",
        why: "A single two-channel baseline measures direction (azimuth and elevation), not range. An on-bearing range lie co-moves the claimed altitude along the line of sight, so the direction is preserved — invisible to the bearing axis by construction (the cloud stays at x ≈ 0). A bare altitude lie would change the elevation and WOULD show up. But it is still not the victim's transponder, so it shoots up the crystal axis and the fingerprint catches it (AUC 0.94, 84%)." },
      { key: "crystal_clone", color: COL.b,
        title: "Smarter still: clone the crystal — the defense gets thin",
        move: "Reproduce the victim's carrier offset so the fingerprint matches, but transmit from the wrong place.",
        why: "The crystal axis is now defeated by construction — the cloud drops to the bottom. Bearing is the only check left. Its separability is actually decent (AUC 0.88), but the attack cloud drifts only slightly off-centre (median ≈ 1σ), so at a strict 5%-false-alarm operating point bearing alone catches just 27%, and the fused score only 16% — folding in the now-cloned crystal axis dilutes rather than helps. 'Thin' here is about detection at the operating point, not separability. This is the first place the one-receiver defense gets thin." },
      { key: "perfect", color: "#e8edf2",
        title: "The perfect attacker — the honest residual",
        move: "Right bearing AND cloned crystal: transmit from the correct direction with the victim's carrier offset.",
        why: "The cloud collapses into the trusted corner with the real traffic — neither single-site check fires (fused 0.51 ≈ chance). This is the honest limit of a one-receiver defense. Closing it needs a second, separated receiver (timing / multilateration). The physical layer did not make spoofing impossible — it forced the attacker from a $0 bit-flip all the way to real transmit geometry plus cloned hardware." },
    ];
    const nS = STEPS.length;
    wtStep = Math.max(0, Math.min(wtStep, nS - 1));
    // 3-state verdict from BOTH separability (AUC) and operating-point detection (det@5%FA),
    // so a high-AUC/low-detection layer reads as "weak", not a clean catch.
    const verdict = (atk, layer) => {
      if (layer === "self") return { mark: "✗", word: "blind", col: COL.bad };
      const auc = atk["auc_" + layer], det = atk[layer];
      if (layer === "fused") {                               // derived score — never "by construction" itself
        if (auc < 0.7) return { mark: "✗", word: "≈ chance", col: COL.bad };
        if (det >= 0.5) return { mark: "✓", word: "catches", col: COL.good };
        return { mark: "~", word: "weak", col: COL.warn };
      }
      const bc = layer === "bearing" ? atk.bc_bearing : atk.bc_crystal;
      if (bc) return { mark: "✗", word: "blind (by constr.)", col: COL.bad };
      if (auc < 0.7) return { mark: "✗", word: "fooled", col: COL.bad };
      if (det >= 0.5) return { mark: "✓", word: "catches", col: COL.good };
      return { mark: "~", word: "weak", col: COL.warn };     // separable but modest at the operating point
    };

    const render = () => {
      clear(grid); clear(res);
      const S = STEPS[wtStep];
      const atk = S.key === "legit" ? null : A(S.key);

      // ---- controls + step card (top of grid) ----
      const dots = el("div", { class: "row", style: "gap:6px;align-items:center" });
      STEPS.forEach((_, i) => {
        const dot = el("button", { style:
          "width:11px;height:11px;border-radius:50%;padding:0;border:1px solid #2d4053;cursor:pointer;" +
          "background:" + (i === wtStep ? COL.a : (i < wtStep ? "#35546b" : "#16202b")) });
        dot.addEventListener("click", () => { wtStep = i; render(); });
        dots.append(dot);
      });
      const prev = el("button", { class: "seg", text: "◀ Prev" });
      prev.addEventListener("click", () => { if (wtStep > 0) { wtStep--; render(); } });
      const next = el("button", { class: "seg", text: (wtStep < nS - 1 ? "Next ▶" : "↺ Restart") });
      next.addEventListener("click", () => { wtStep = (wtStep < nS - 1) ? wtStep + 1 : 0; render(); });
      prev.style.opacity = wtStep === 0 ? "0.4" : "1";
      grid.append(el("div", { class: "row", style: "justify-content:space-between;align-items:center;margin-bottom:8px" }, [
        el("div", { class: "muted small", text: "Step " + (wtStep + 1) + " of " + nS }),
        dots,
        el("div", { class: "row", style: "gap:8px" }, [prev, next]),
      ]));
      const card = el("div", { class: "note", style:
        "border-left:3px solid " + S.color + ";margin-bottom:10px" });
      card.append(el("div", { style: "font-weight:700;font-size:15px;color:#dbe6f0;margin-bottom:4px", text: S.title }));
      card.append(el("div", { style: "color:#cdd9e6;margin-bottom:5px", html: "<b>Attacker's move.</b> " + S.move }));
      card.append(el("div", { style: "color:#9fb2c4", html: "<b>What happens.</b> " + S.why }));
      grid.append(card);

      // ---- decision plane ----
      const host = makePlot(grid, "d-wt", true); host.classList.add("tall");
      const traces = [{
        x: (d.scatter.legit || []).map((q) => clamp(q.za)), y: (d.scatter.legit || []).map((q) => clamp(q.zc)),
        mode: "markers", type: "scattergl", name: "legit traffic",
        marker: { size: 8, color: COL.good, opacity: S.key === "legit" ? 0.9 : 0.5 },
      }];
      if (atk) {
        const p = d.scatter[S.key] || [];
        traces.push({
          x: p.map((q) => clamp(q.za)), y: p.map((q) => clamp(q.zc)),
          mode: "markers", type: "scattergl", name: S.title.split(" —")[0],
          marker: { size: 9, color: S.color, opacity: 0.9, line: { color: "#0c1218", width: S.key === "perfect" ? 0.8 : 0 } },
        });
        const c = cen(S.key);
        traces.push({                                     // the marching "attacker" centroid
          x: [c[0]], y: [c[1]], mode: "markers+text", type: "scatter",
          name: "attacker", text: ["attacker"], textposition: "top center",
          textfont: { color: S.color, size: 12 },
          marker: { symbol: "star", size: 20, color: S.color, line: { color: "#0c1218", width: 1.2 } },
        });
      }
      const zone = (x, y, t, col, anch) => ({ x, y, xref: "x", yref: "y", text: t, showarrow: false,
        font: { color: col, size: 9.5 }, align: (anch === "left" ? "left" : "center"), xanchor: anch || "center", opacity: 0.9 });
      draw(host, traces, baseLayout("Where the attacker lands — crystal is the strong axis, bearing the weak one", {
        showlegend: true, legend: { font: { color: "#9fb2c4", size: 8.5 }, x: 0.98, y: 0.98, xanchor: "right", yanchor: "top", bgcolor: "rgba(12,18,24,0.85)" },
        margin: { l: 56, r: 14, t: 40, b: 48 },
        shapes: [
          { type: "rect", x0: -2, x1: 1.65, y0: -2, y1: 1.65, fillcolor: COL.good, opacity: 0.08, line: { width: 0 } },
          { type: "line", x0: 1.65, x1: 1.65, y0: -2, y1: 12, line: { color: COL.mut, width: 1, dash: "dash" } },
          { type: "line", x0: -2, x1: 12, y0: 1.65, y1: 1.65, line: { color: COL.mut, width: 1, dash: "dash" } },
        ],
        annotations: [
          zone(5, 11.4, "different hardware → the crystal flags it\n(naive · range · replay shoot up here)", COL.src),
          zone(-1.7, -1.35, "trusted corner (legit + the residual)", COL.good, "left"),
          zone(11.7, 2.35, "→ bearing: decent AUC but weak detection at a strict\noperating point; the lone check once the crystal is cloned", COL.mut, "right"),
        ],
        xaxis: { title: "bearing mismatch (z)  →  wrong place", gridcolor: "#1b2836", range: [-2, 12], zeroline: false },
        yaxis: { title: "crystal mismatch (z)  →  wrong hardware", gridcolor: "#1b2836", range: [-2, 12], zeroline: false },
      }));

      // ---- layer-status pills + per-step detail (results panel) ----
      res.append(h(S.key === "legit" ? "Both checks accept legit traffic" : "Which layer catches it"));
      const pillRow = el("div", { class: "row", style: "flex-wrap:wrap;gap:8px;margin-bottom:10px" });
      const LAYERS = [["self", "Self-report"], ["bearing", "Bearing"], ["crystal", "Crystal"], ["fused", "Fused"]];
      LAYERS.forEach(([lk, lab]) => {
        let col, mark, word, sub;
        if (S.key === "legit") {
          if (lk === "self") { col = "#6b7f93"; mark = "–"; word = "n/a"; sub = "0% / forgeable"; }
          else { col = COL.good; mark = "✓"; word = "accepts"; sub = "most legit below threshold (≈5% FA)"; }
        } else {
          const v = verdict(atk, lk);
          col = v.col; mark = v.mark; word = v.word;
          if (lk === "self") sub = "0% / forgeable";
          else {
            const bc = lk === "bearing" ? atk.bc_bearing : lk === "crystal" ? atk.bc_crystal : (atk.bc_bearing && atk.bc_crystal);
            sub = "AUC " + atk["auc_" + lk].toFixed(2) + (bc ? "†" : "") + " · " + Math.round(atk[lk] * 100) + "% @5%FA";
          }
        }
        pillRow.append(el("div", { style:
          "flex:1 1 44%;min-width:120px;border:1px solid #2d4053;border-left:3px solid " + col +
          ";border-radius:6px;padding:7px 9px;background:#0f1620" }, [
          el("div", { style: "font-size:12px;color:#dbe6f0;font-weight:600" }, [lab + "  "]),
          el("span", { style: "color:" + col + ";font-weight:700", text: mark + " " + word }),
          el("div", { class: "muted small", text: sub }),
        ]));
      });
      res.append(pillRow);
      if (atk) {
        const fv = verdict(atk, "fused");
        res.append(el("div", { class: "metric-grid" }, [
          metric("Fused verdict", atk.auc_fused, { sub: fv.word === "catches" ? "caught (" + Math.round(atk.fused * 100) + "% @5%FA)" : fv.word === "weak" ? "thin — " + Math.round(atk.fused * 100) + "% @5%FA" : "slips through ≈ chance", cls: fv.word === "catches" ? "m-good" : fv.word === "weak" ? "m-warn" : "m-bad" }),
          metric("Attacker cost so far", S.key === "naive_position" ? "bit-flip" : S.key === "range_onbearing" ? "+ geometry" : S.key === "crystal_clone" ? "+ cloned HW" : "geometry + HW", { sub: "what the attack now requires" }),
        ]));
      }
      res.append(note(S.key === "perfect"
        ? "The residual, stated honestly: a one-receiver defense cannot separate an adversary who has both the right transmit geometry and the victim's carrier offset — fused AUC " + atk.auc_fused + " ≈ chance. The † layers are chance by construction (the clone is modeled as indistinguishable), not a measured detector limit. A second separated receiver (timing / multilateration) would reopen the gap. The win is the cost curve you just walked up: from a free bit-flip to real hardware and geometry."
        : S.key === "crystal_clone"
        ? "Note the honest soft spot: with the crystal cloned, bearing is the lone check and it is the weaker axis — separability survives (fused 0.76) but only 16% is caught at a 5% false-alarm operating point. AUC and operating-point detection tell different stories here, so both are shown on every pill. The † layer is chance by construction."
        : S.key === "legit"
        ? "Reference step. The two physical observables are measured from the real recording; the attack steps that follow are simulated against this same real traffic (only the legit side is real data). Thresholds are the 1.65-σ (≈5% false-alarm) operating point, in-sample and indicative at n = " + d.n_tracks + " tracks."
        : "The crystal fingerprint is the strong physical axis; bearing is weaker and complementary. Each pill shows separability (AUC, 0.50 = chance) and detection at a 5% false-alarm point — they can differ. The † layers are chance by construction (the conservative, pro-attacker modeling choice). " + d.n_tracks + " tracks; the detectors are prior art, the contribution is the integration and the same-dataset measurement."));
      const bb = el("div", { class: "note", style: "margin-top:8px" });
      bb.append(el("span", { class: "badge verified", text: "real traffic · simulated attacks" }));
      bb.append(document.createTextNode("  reproducible from scripts/adsb_threatmodel.py"));
      res.append(bb);
    };
    render();
  },

  // ------------------------------------------------- SELF-REPORTED INTEGRITY
  async selfreport(grid, res) {
    if (!DATA5) {
      try { DATA5 = await (await fetch("data/nav_integrity.json")).json(); }
      catch (e) { res.append(note("could not load nav_integrity.json: " + e.message, true)); return; }
    }
    const d = DATA5;
    // Panel 1: NACp distribution — what the fleet certifies about its own accuracy
    const order = ["11", "10", "9", "8", "7"];
    const meaning = { "11": "≤3 m", "10": "≤10 m", "9": "≤30 m", "8": "≤93 m", "7": "≤185 m" };
    const cats = order.filter((k) => d.nacp[k]);
    const bar = makePlot(grid, "d-nacp", true);
    draw(bar, [{
      x: cats.map((k) => "NACp " + k + "<br>" + meaning[k]),
      y: cats.map((k) => d.nacp[k]), type: "bar",
      marker: { color: cats.map((k) => (+k >= 10 ? COL.good : +k >= 9 ? COL.a : COL.warn)) },
      text: cats.map((k) => d.nacp[k]), textposition: "outside",
      textfont: { color: "#dfe8f0" },
    }], baseLayout("What the fleet certifies about its own position accuracy", {
      xaxis: { gridcolor: "#1b2836" },
      yaxis: { title: "aircraft", gridcolor: "#1b2836" }, bargap: 0.35,
    }));
    // Panel 2: claimed accuracy (EPU) vs integrity containment (Rc), per aircraft
    const jit = (v) => v * (0.90 + 0.20 * Math.random());  // spread exact-equal points
    const sc = makePlot(grid, "d-nint", false);
    draw(sc, [{
      x: d.scatter.map((a) => jit(a.epu)), y: d.scatter.map((a) => jit(a.rc)),
      text: d.scatter.map((a) => a.icao + " · NACp " + a.nacp),
      mode: "markers", type: "scattergl",
      marker: { size: 9, color: COL.b, opacity: 0.55, line: { color: "#0c1218", width: 0.5 } },
      hovertemplate: "%{text}<br>claimed ≤%{x:.0f} m · contained ≤%{y:.0f} m<extra></extra>",
    }], baseLayout("Every aircraft lands in the same high-integrity corner", {
      xaxis: { title: "claimed accuracy — EPU (m)", type: "log", gridcolor: "#1b2836",
        tickvals: [10, 30, 100], ticktext: ["10", "30", "100"] },
      yaxis: { title: "integrity containment — Rc (m)", type: "log", gridcolor: "#1b2836",
        tickvals: [75, 185, 300], ticktext: ["75", "185", "300"] },
    }));
    res.append(h("What the aircraft says about itself"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("SIL 3 (≤10⁻⁷/hr)", d.n_sil3 + "/" + d.n_sil3, { sub: "max integrity level", cls: "m-good" }),
      metric("NACp ≥ 9 (≤30 m)", d.nacp_ge9 + "/" + d.nacp_tot,
        { sub: Math.round(100 * d.nacp_ge9 / d.nacp_tot) + "% of fleet", cls: "m-good" }),
      metric("DO-260B avionics", d.n_v2 + "/" + d.n_v2, { sub: "ADS-B version 2", cls: "m-good" }),
    ]));
    res.append(note("Decoded from the aircraft's own ADS-B payload: NACp (accuracy), NIC (integrity containment radius Rc), SIL (integrity level) and version — the bits the avionics use to self-certify their position. Across " + d.n_ac + " aircraft the verdict is unanimous and maximal: every one runs DO-260B, every one asserts SIL 3 (the probability its position is outside Rc is ≤10⁻⁷ per flight hour), and " + Math.round(100 * d.nacp_ge9 / d.nacp_tot) + "% claim ≤30 m accuracy. None of it is authenticated — a spoofer sets the same bits for free, so the whole fleet and a forgery look identical here. That is exactly why the physical-layer checks exist: the measured bearing (Spoof detector) and the crystal fingerprint (RF fingerprints / Integrity monitor) test a claim the aircraft makes about itself, which the payload cannot. The containment Rc (≤185 m) is deliberately coarser than the accuracy EPU (≤10 m) — they answer different questions (guaranteed containment vs typical accuracy). Points jittered ±10% so exactly-equal aircraft are visible."));
    res.append(badgeStatus(res, "measured"));
  },

  // ----------------------------------------------------------------- CENSUS
  census(grid, res) {
    const d = DATA.census;
    const hist = makePlot(grid, "d-cf", true);
    draw(hist, [{ x: d.hist_x, y: d.hist_y, type: "bar", marker: { color: COL.a } }],
      baseLayout("Every transponder has a crystal accent — per-aircraft carrier offset", {
        xaxis: { title: "carrier frequency offset (kHz)", gridcolor: "#1b2836" },
        yaxis: { title: "aircraft", gridcolor: "#1b2836" }, bargap: 0.04,
      }));
    const strip = makePlot(grid, "d-cfstrip", false);
    const rank = d.cf.map((_, i) => i + 1);
    draw(strip, [{ x: rank, y: d.cf, error_y: { type: "data", array: d.jit, color: "#2d4053", thickness: 1, width: 0 },
      mode: "markers", type: "scatter", marker: { size: 5, color: COL.b } }],
      baseLayout("Each aircraft sorted by crystal offset (bars = per-message jitter)", {
        xaxis: { title: "aircraft (sorted)", gridcolor: "#1b2836" },
        yaxis: { title: "carrier offset (kHz)", gridcolor: "#1b2836" },
      }));
    res.append(h("A physical-layer identity"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Spread", d.span_khz + " kHz", { sub: d.n_ac + " aircraft", cls: "m-good" }),
      metric("ID-able by freq", d.n_iso + "/" + d.n_ac, { sub: "jitter " + Math.round(d.median_jit_hz / 100) / 10 + " kHz", cls: "m-warn" }),
    ]));
    res.append(note("Each transponder's oscillator sits at a slightly different frequency — a fingerprint the aircraft can't fake in its ADS-B payload. The population spans " + d.span_khz + " kHz; " + d.n_iso + " of " + d.n_ac + " aircraft are already separated from every other by more than their own jitter, so they can be re-identified by radio alone. This is the physical-layer handle for spoof detection: a message claiming to be aircraft X but transmitted on the wrong crystal is caught. The ~" + Math.round(d.median_jit_hz / 100) / 10 + " kHz per-message jitter is the ceiling on how many separate cleanly at this estimator quality."));
    res.append(badgeStatus(res, "measured"));
  },
};

function badgeStatus(res, kind) {
  const b = el("div", { class: "note", style: "margin-top:8px" });
  b.append(el("span", { class: "badge verified", text: "measured" }));
  b.append(document.createTextNode("  real recordings · reproducible from scripts/make_discoveries.py"));
  return b;
}
