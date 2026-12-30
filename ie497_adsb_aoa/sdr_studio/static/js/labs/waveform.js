import { el, clear, slider, segmented, metric, h, note, expl, badge } from "../ui.js";
import { draw, baseLayout, makePlot, COL } from "../plot.js";

let fsMhz = 8, noiseDb = -25, collision = false, t0b = 2.5, ampb = 0, cfoKhz = 120, seedA = 1, seedB = 9;

export const waveformLab = {
  id: "waveform", name: "ADS-B Waveform", icon: "⎍", tag: "collisions",
  mode: "plots", params: {},

  applyParams(p) {
    if (p.fsMhz != null) fsMhz = p.fsMhz;
    if (p.noiseDb != null) noiseDb = p.noiseDb;
    if (p.collision != null) collision = p.collision;
    if (p.cfoKhz != null) cfoKhz = p.cfoKhz;
    if (p.ampb != null) ampb = p.ampb;
  },

  panel(ctx) {
    const p = clear(ctx.els.params);
    p.append(el("div", { class: "lab-title", text: "ADS-B Waveform & Collisions" }));
    p.append(el("div", { class: "lab-desc", text: "Synthesize the Mode-S extended-squitter waveform (8 µs preamble + 112 PPM bits) at any sample rate, overlap a second transmission, and watch the preamble correlator and CRC decode." }));

    p.append(h("Sampling & noise"));
    p.append(slider("Sample rate", { min: 2.4, max: 20, step: 0.2, value: fsMhz, unit: "MHz", fmt: (v) => (+v).toFixed(1) }, (v) => { fsMhz = v; this.update(ctx); }));
    p.append(slider("Noise floor", { min: -40, max: -6, step: 1, value: noiseDb, unit: "dB" }, (v) => { noiseDb = v; this.update(ctx); }));
    p.append(note("The real captures are 2.4 MSPS — slide down to 2.4 and watch the CRC break (≈30 % bit errors). ≥4 MSPS decodes cleanly: the project's core sampling limit, live."));

    p.append(h("Collision (2nd transmitter)"));
    const t = el("button", { class: "btn sm" + (collision ? " on" : ""), text: collision ? "collision: on" : "collision: off" });
    t.addEventListener("click", () => { collision = !collision; this.panel(ctx); this.update(ctx); });
    p.append(t);
    if (collision) {
      p.append(slider("Offset Δt", { min: 0, max: 20, step: 0.5, value: t0b, unit: "µs", fmt: (v) => (+v).toFixed(1) }, (v) => { t0b = v; this.update(ctx); }));
      p.append(slider("Rel. power", { min: -15, max: 10, step: 1, value: ampb, unit: "dB" }, (v) => { ampb = v; this.update(ctx); }));
      p.append(slider("Carrier Δf", { min: 0, max: 500, step: 10, value: cfoKhz, unit: "kHz" }, (v) => { cfoKhz = v; this.update(ctx); }));
    }
  },

  async update(ctx) {
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    const sources = [{ t0_us: 0, amp_db: 0, cfo_hz: 0, seed: seedA }];
    if (collision) sources.push({ t0_us: t0b, amp_db: ampb, cfo_hz: cfoKhz * 1e3, seed: seedB });
    let d;
    try { d = await ctx.API.waveform({ fs_mhz: fsMhz, noise_db: noiseDb, sources }); }
    catch (e) { res.append(note("error: " + e.message, true)); return; }

    // |IQ| envelope
    const env = makePlot(grid, "wf-env", true);
    const shapes = [{ type: "rect", x0: 0, x1: 8, y0: 0, y1: 1.05, yref: "paper", fillcolor: "rgba(79,209,197,0.07)", line: { width: 0 } }];
    draw(env, [{ x: d.t_us, y: d.mag, line: { color: COL.a, width: 1 }, fill: "tozeroy", fillcolor: "rgba(79,209,197,0.12)" }],
      baseLayout(`|IQ| envelope — ${d.fs_mhz.toFixed(1)} MSPS (shaded = preamble window)`, {
        xaxis: { title: "time (µs)", gridcolor: "#1b2836" }, yaxis: { title: "|x|", gridcolor: "#1b2836" }, shapes }));

    // preamble correlation
    const corr = makePlot(grid, "wf-corr", true);
    const pk = d.decode.detected ? [{ type: "line", x0: d.decode.start_us, x1: d.decode.start_us, y0: 0, y1: 1, yref: "paper", line: { color: COL.good, width: 1, dash: "dot" } }] : [];
    draw(corr, [{ x: d.corr_t_us, y: d.corr, line: { color: COL.b, width: 1.5 } }],
      baseLayout("Preamble correlation", { xaxis: { title: "lag (µs)", gridcolor: "#1b2836" }, yaxis: { title: "corr", gridcolor: "#1b2836" }, shapes: pk }));

    // decode result
    res.append(h("Decode"));
    const ok = d.decode.crc_ok;
    res.append(el("div", { class: "metric-grid" }, [
      metric("CRC", ok ? "PASS" : "FAIL", { cls: ok ? "m-good" : "m-bad", sub: d.decode.detected ? `peak ${d.decode.peak.toFixed(2)}` : "no preamble" }),
      metric("Bit errors", d.biterr == null ? "—" : `${d.biterr}/${d.n_bits}`, { cls: d.biterr === 0 ? "m-good" : d.biterr < 12 ? "m-warn" : "m-bad", sub: "vs truth" }),
    ]));
    const b = el("div", { class: "row" }, [badge(ok ? "verified" : "negative"),
      el("span", { class: "muted small", text: ok ? "frame recovered, parity clean" : "parity failed — collision/undersampling" })]);
    res.append(b);
    res.append(expl("How the decode works",
      "The correlator slides the 4-pulse preamble template over |IQ|; its peak marks frame start. Each 1 µs bit is PPM — a pulse in the first half is a '1', second half a '0'. The 24-bit Mode-S parity (generator 0x1FFF409) must divide to zero. At 2.4 MSPS a 1 µs bit is only 2.4 samples, so half-bit decisions smear and the parity fails — exactly the wall the real captures hit."));
  },
};
