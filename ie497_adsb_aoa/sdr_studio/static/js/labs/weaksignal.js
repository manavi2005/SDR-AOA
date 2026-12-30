import { el, clear, slider, metric, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, COL } from "../plot.js";

let snrDb = -12, intUs = 120, fsMhz = 2.4, carrierHz = 0, nCh = 2, pfa = 1e-3;
const SERIES = {
  "coherent (multi-ch)": COL.a, "coherent (1 ch)": COL.b,
  "wrong-carrier (incoh)": COL.warn, "random-time (control)": COL.mut,
};

export const weaksignalLab = {
  id: "weaksignal", name: "Weak-Signal Lab", icon: "☌", tag: "detection",
  mode: "plots", params: {},

  applyParams(p) {
    if (p.snrDb != null) snrDb = p.snrDb;
    if (p.intUs != null) intUs = p.intUs;
    if (p.fsMhz != null) fsMhz = p.fsMhz;
    if (p.carrierHz != null) carrierHz = p.carrierHz;
    if (p.nCh != null) nCh = p.nCh;
  },

  panel(ctx) {
    const p = clear(ctx.els.params);
    p.append(el("div", { class: "lab-title", text: "Weak-Signal Detection" }));
    p.append(el("div", { class: "lab-desc", text: "Carrier-assisted coherent detection of a known waveform in noise. Coherent integration buys up to 10·log₁₀(N) dB — but only if the carrier is tracked; a prediction error walks the phase off (×sinc(Δf·T))." }));

    p.append(h("Signal & processing"));
    p.append(slider("Input SNR", { min: -30, max: 0, step: 0.5, value: snrDb, unit: "dB" }, (v) => { snrDb = v; this.update(ctx); }));
    p.append(slider("Integration", { min: 20, max: 2000, step: 20, value: intUs, unit: "µs" }, (v) => { intUs = v; this.update(ctx); }));
    p.append(slider("Sample rate", { min: 2, max: 20, step: 0.4, value: fsMhz, unit: "MHz", fmt: (v) => (+v).toFixed(1) }, (v) => { fsMhz = v; this.update(ctx); }));
    p.append(slider("Coherent channels", { min: 1, max: 5, step: 1, value: nCh }, (v) => { nCh = v; this.update(ctx); }));
    p.append(h("Carrier knowledge"));
    p.append(slider("Carrier error Δf", { min: 0, max: 5000, step: 50, value: carrierHz, unit: "Hz" }, (v) => { carrierHz = v; this.update(ctx); }));
    p.append(note("Wrong-carrier and random-time are the honest controls: without a correct carrier the coherent gain collapses to the incoherent √N, and with no time alignment the ROC sits on the chance diagonal."));
  },

  async update(ctx) {
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    let d;
    try { d = await ctx.API.detection({ snr_db: snrDb, int_time_us: intUs, fs_mhz: fsMhz, carrier_err_hz: carrierHz, n_channels: nCh, target_pfa: pfa }); }
    catch (e) { res.append(note("error: " + e.message, true)); return; }

    // ROC
    const roc = makePlot(grid, "ws-roc", true);
    const traces = Object.entries(d.roc).map(([k, y]) => ({ x: d.pfa, y, name: k, line: { color: SERIES[k] || COL.a, width: 2 } }));
    traces.push({ x: [1e-4, 1], y: [1e-4, 1], name: "chance", line: { color: "#2d4053", width: 1, dash: "dot" } });
    draw(roc, traces, baseLayout("ROC — detection vs false-alarm", {
      showlegend: true, legend: { font: { color: "#9fb2c4", size: 9 }, x: 0.55, y: 0.25, bgcolor: "rgba(10,16,24,0.5)" },
      xaxis: { title: "P(false alarm)", type: "log", range: [-4, 0], gridcolor: "#1b2836" },
      yaxis: { title: "P(detect)", range: [0, 1.02], gridcolor: "#1b2836" } }));

    // Pd vs SNR
    const sweep = makePlot(grid, "ws-sweep", true);
    const s = d.pd_vs_snr;
    const st = Object.keys(SERIES).filter((k) => s[k]).map((k) => ({ x: s.snr_db, y: s[k], name: k, line: { color: SERIES[k], width: 2 } }));
    st.push({ x: [snrDb, snrDb], y: [0, 1], name: "current", line: { color: "#dbe6f0", width: 1, dash: "dot" } });
    draw(sweep, st, baseLayout(`P(detect) vs input SNR  @ Pfa=${pfa}`, {
      xaxis: { title: "input SNR (dB)", gridcolor: "#1b2836" }, yaxis: { title: "P(detect)", range: [0, 1.02], gridcolor: "#1b2836" } }));

    res.append(h("At this operating point"));
    const g = d.gain_db["coherent (multi-ch)"];
    res.append(el("div", { class: "metric-grid" }, [
      metric("Proc. gain", g.toFixed(1) + " dB", { cls: "m-accent", sub: `${Math.round(d.n_samples)} samples` }),
      metric("P(detect)", (100 * d.pd_at_target["coherent (multi-ch)"]).toFixed(0) + " %", { cls: d.pd_at_target["coherent (multi-ch)"] > 0.9 ? "m-good" : d.pd_at_target["coherent (multi-ch)"] > 0.5 ? "m-warn" : "m-bad", sub: `@Pfa ${pfa}` }),
    ]));
    res.append(h("Coherence penalty"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("sinc(Δf·T)", d.sinc.toFixed(3), { cls: d.sinc > 0.8 ? "m-good" : d.sinc > 0.4 ? "m-warn" : "m-bad", sub: "phase walk-off" }),
      metric("SNR out", d.snr_out_db["coherent (multi-ch)"].toFixed(1) + " dB", { sub: "post-integration" }),
    ]));
    res.append(expl("Detection ≠ decode",
      "This is the probability of declaring 'a frame is here', not of reading its bits or confirming identity. A detector can flag an aircraft far below the SNR a CRC-exact decode needs — useful for counting traffic and steering recovery, but it is not an identification."));
  },
};
