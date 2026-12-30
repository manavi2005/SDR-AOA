import { el, clear, h, note, badge, segmented, expl } from "../ui.js";
import { labHeader, provChip, registerSelfTest } from "../provenance.js";
import { TIMELINE, CLASSIFICATION, loadMetrology, datum } from "../findings.js";
import { draw, baseLayout, makePlot, COL } from "../plot.js";

// =============================================================================
// Research Atlas (spec section 11): two honest views over the project's record.
//   • Timeline  — the real research arc from findings.TIMELINE, negatives and
//                 corrections first-class, each milestone a hand-off to its lab.
//   • Findings  — the original card browser (kept verbatim below) of reproducible
//                 / illustrative results, each wired to a lab + array preset.
// STATIC-SAFE: no ctx.API. Narrative content + static data/metrology.json only.
// =============================================================================

// ---- Findings card catalog (UNCHANGED — the original Atlas functionality) --- //
const FINDINGS = [
  { t: "Sub-degree AoA, cross-date", s: "measured", lab: "beamforming", preset: "adsb_pair",
    m: "Coherent 2-ch inter-antenna phase vs decoded CPR geometry.", r: "Bearing residual ≈0.17° on a held-out day with no refit.",
    p: { view: "2d", method: "das" } },
  { t: "Complex collision separation", s: "measured", lab: "beamforming", preset: "adsb_pair",
    m: "Complex (amp+phase) spatial null vs phase-only, on real overlaps.", r: "+16 dB on the victim (1.56×) — amplitude imbalance is the lever.",
    p: { view: "2d", method: "zf" } },
  { t: "Beamforming MRC gain", s: "measured", lab: "beamforming", preset: "adsb_pair",
    m: "Maximum-ratio combine of the two coherent channels.", r: "+3.1 dB, partly complementary with coherent demod.",
    p: { view: "3d", method: "mrc" } },
  { t: "2-channel SIC beats the nulling wall", s: "simulation", lab: "beamforming", preset: "adsb_pair",
    m: "Decision-directed FIR cancellation of the decoded dominant.", r: "17 vs ~0 recovered at ISR 0 — but 0 extra on real masked frames.",
    p: { view: "2d", method: "zf" } },
  { t: "Faded-frame gap-fill", s: "measured", lab: "weaksignal", preset: "adsb_pair",
    m: "Carrier-guided coherent recovery in interior coverage gaps.", r: "53 real DF17 frames recovered; shuffled-control = 0.",
    p: { snrDb: -14, intUs: 120, carrierHz: 0, nCh: 2 } },
  { t: "Carrier-tracking prediction", s: "measured", lab: "waveform", preset: "adsb_pair",
    m: "Held-out per-aircraft carrier-frequency prediction.", r: "~84–95 Hz median error (floor ~120 Hz), leakage-safe.",
    p: { fsMhz: 8, collision: false } },
  { t: "RF transmitter fingerprint / anti-spoof", s: "measured", lab: "observability", preset: "adsb_pair",
    m: "von Mises GLRT on per-emitter carrier + channel signature.", r: "AUC ≈0.97 separating claimed-vs-physical emitter.",
    p: { view: "svd" } },
  { t: "Doppler speed-gun", s: "measured", lab: "waveform", preset: "adsb_pair",
    m: "Radial velocity from the carrier Doppler slope.", r: "Blind speed/miss-distance within tens of kt of ADS-B.",
    p: { fsMhz: 8, collision: true, cfoKhz: 240 } },
  { t: "Receiver self-localization", s: "partial", lab: "localization", preset: "adsb_pair",
    m: "Wrapped-phase blind fix over many known aircraft.", r: "Initially reported ~310 m; did not robustly reproduce — corrected to sub-km blind (~0.74–0.91 km), North-biased.",
    p: { landView: "3d", struct_amp_deg: 0 } },
  { t: "Cross-date baseline freeze", s: "measured", lab: "observability", preset: "adsb_pair",
    m: "Fit the 3.3 m baseline on one day, apply to another.", r: "Repeatable to ≈3 cm — the amplitude pattern is receiver-fixed.",
    p: { view: "3d" } },
  { t: "Multi-scatterer “>260 m” bias", s: "negative", lab: "multipath", preset: "adsb_pair_rooftop",
    m: "Image-source multipath over real geometry.", r: "Refuted on real data — single-reflector caps ≈90 m, aircraft-fragile.",
    p: { level: 3, plotKind: "sky" } },
  { t: "Group-delay baseline measurement", s: "negative", lab: "waveform", preset: "adsb_pair",
    m: "Cross-spectrum differential delay to size the baseline.", r: "Bandwidth-limited at 2.4 MSPS — cannot separate 3.3 vs 3.9 m.",
    p: { fsMhz: 2.4, collision: false } },
  { t: "RX3 coherent lock", s: "negative", lab: "observability", preset: "adsb_pair_rx3",
    m: "Software-sync a free-running 3rd dongle via aircraft beacons.", r: "LO phase noise washes out across-burst coherence.",
    p: { view: "svd" } },
  { t: "ADS-B-free blind bearing", s: "negative", lab: "localization", preset: "adsb_pair",
    m: "Resolve the 12λ ambiguity without reading positions.", r: "6% vs 2.8% random — kinematic search is the real path.",
    p: { landView: "3d", struct_amp_deg: 40 } },
  { t: "Non-coplanar array breaks the gauge", s: "simulation", lab: "planner", preset: "noncoplanar4",
    m: "Add a vertical baseline; score conditioning + localization.", r: "Rank→3, condition number drops — the recommended next build.",
    p: {} },
];
const BADGE = { measured: "verified", simulation: "simulation", negative: "negative", partial: "partial" };

// ---- classification + colour maps (derived from the shared vocabulary) ------ //
const CLS = Object.fromEntries(CLASSIFICATION.map((c) => [c.k, c]));
// timeline status -> plot colour (badge class gives the on-card colour)
const TL_COL = { verified: COL.good, preliminary: COL.warn, inconclusive: COL.src, negative: COL.bad, not_tested: COL.b };
const TL_ORDER = ["verified", "preliminary", "inconclusive", "negative", "not_tested"];
// findings status -> plot colour
const FN_COL = { measured: COL.good, simulation: COL.b, negative: COL.bad, partial: COL.warn };
const FN_ORDER = ["measured", "simulation", "negative", "partial"];

// an entry is a "correction" when its text records us revising our own number.
const CORRECTION = /correct|initially reported|does not (?:robustly )?reproduce/i;
const isCorrection = (e) => CORRECTION.test(`${e.title} ${e.note}`);

// Verified instrument anchors to surface alongside the arc — READ from the JSON,
// never hard-coded. [dotted path, short label].
const ANCHORS = [
  ["coherence.perburst_median", "Per-burst coherence"],
  ["noise_coupling.isolation_db_dec8", "Inter-channel isolation"],
  ["oscillator.ppm_dec8", "Fleet-recovered LO drift"],
  ["observability.ess_weak", "Effective looks, weak axis"],
  ["observability.err_empirical_km", "Blind self-loc error"],
];
const UNIT = { "noise_coupling.isolation_db_dec8": " dB", "oscillator.ppm_dec8": " ppm", "observability.err_empirical_km": " km" };

// ---- pure aggregation (the one quantitative "model" in this lab) ------------ //
function countByStatus(entries, key = "status") {
  const c = {};
  for (const e of entries) { const s = e[key]; c[s] = (c[s] || 0) + 1; }
  return c;
}

// ---- self-tests (spec section 14) ------------------------------------------ //
registerSelfTest("atlas", "every timeline status is a known classification", () => {
  const bad = TIMELINE.filter((e) => !CLS[e.status]).map((e) => e.status);
  return { pass: bad.length === 0, detail: bad.length ? "unknown: " + bad.join(", ") : `${TIMELINE.length} entries ✓` };
});
registerSelfTest("atlas", "every findings status maps to a badge kind", () => {
  const bad = FINDINGS.filter((f) => !BADGE[f.s]).map((f) => f.s);
  return { pass: bad.length === 0, detail: bad.length ? "unknown: " + bad.join(", ") : `${FINDINGS.length} cards ✓` };
});
registerSelfTest("atlas", "status aggregation is exact (limiting case)", () => {
  // known input -> known output
  const c = countByStatus([{ status: "negative" }, { status: "negative" }, { status: "verified" }]);
  const unit = c.negative === 2 && c.verified === 1 && Object.keys(c).length === 2;
  // conservation: counts over the real timeline sum to its length
  const total = Object.values(countByStatus(TIMELINE)).reduce((a, b) => a + b, 0);
  return { pass: unit && total === TIMELINE.length, detail: `3→{neg:2,ver:1}; Σ=${total}/${TIMELINE.length}` };
});
registerSelfTest("atlas", "negatives & corrections are present (first-class)", () => {
  const neg = TIMELINE.filter((e) => e.status === "negative").length;
  const corr = TIMELINE.filter(isCorrection).length;
  return { pass: neg >= 1 && corr >= 1, detail: `${neg} negative · ${corr} correction` };
});

// ---- module state ----------------------------------------------------------- //
let view = "timeline", tFilter = "all", fFilter = "all", query = "", metro = null;

export const atlasLab = {
  id: "atlas", name: "Research Atlas", icon: "❖", tag: "research arc",
  section: "LEARN", mode: "plots", flagship: false, params: {},

  applyParams(p) {
    if (p && (p.view === "timeline" || p.view === "findings")) view = p.view;
  },

  panel(ctx) {
    const p = clear(ctx.els.params);
    p.append(labHeader("Research Atlas",
      "The project's research arc and findings, honestly tagged by evidence. Negative results and corrections are first-class — a negative with a mechanism is the strongest material here.",
      { testGroup: "atlas", chips: ["real", "derived", "theory", "synthetic", "illustrative"] }));

    p.append(h("View"));
    p.append(segmented([{ value: "timeline", label: "Timeline" }, { value: "findings", label: "Findings" }], view,
      (v) => { view = v; this.panel(ctx); this.update(ctx); }));

    p.append(h("Filter"));
    if (view === "timeline") {
      const sel = el("select", { style: "width:100%" }, [
        el("option", { value: "all", ...(tFilter === "all" ? { selected: "" } : {}) }, ["All statuses"]),
        ...CLASSIFICATION.map((c) => el("option", { value: c.k, ...(tFilter === c.k ? { selected: "" } : {}) }, [c.t])),
      ]);
      sel.addEventListener("change", () => { tFilter = sel.value; this.update(ctx); });
      p.append(sel);
    } else {
      p.append(segmented([{ value: "all", label: "All" }, { value: "measured", label: "Measured" },
        { value: "simulation", label: "Sim" }, { value: "negative", label: "Negative" }, { value: "partial", label: "Partial" }], fFilter,
        (v) => { fFilter = v; this.update(ctx); }));
    }
    const q = el("input", { type: "text", placeholder: "search the record…", value: query, style: "width:100%;margin-top:8px" });
    q.addEventListener("input", () => { query = q.value; this.update(ctx); });
    p.append(q);

    p.append(note(view === "timeline"
      ? "The arc is hand-authored narrative over the shared findings module. Status words follow the project's classification vocabulary; click a milestone with a ↳ link to open the lab behind it."
      : "Each card loads the array preset + lab that reproduces or illustrates the result. Honestly tagged: measured / simulation / negative / partial.", false));

    // load the real metrology numbers once, then re-render the anchors.
    if (!metro) loadMetrology().then((m) => { metro = m; this.update(ctx); }).catch(() => {});
  },

  update(ctx) {
    const grid = clear(ctx.els.plotHost);
    const res = clear(ctx.els.results);
    if (view === "timeline") renderTimeline(ctx, grid, res);
    else renderFindings(ctx, grid, res);
  },
};

// ============================== TIMELINE VIEW ================================= //
function renderTimeline(ctx, grid, res) {
  const q = query.trim().toLowerCase();
  const matchQ = (e) => !q || `${e.phase} ${e.title} ${e.note}`.toLowerCase().includes(q);
  const qSet = TIMELINE.filter(matchQ);
  const shown = qSet.filter((e) => tFilter === "all" || e.status === tFilter);

  // evidence-mix bar (reflects the search; illustrative aggregation of the arc)
  const barHost = makePlot(grid, "atlas-tl-dist", true);
  statusBar(barHost, countByStatus(qSet), TL_ORDER, TL_COL, "Evidence mix across the arc");

  // the timeline itself, full-width spine of milestones
  const wrap = el("div", { style: "grid-column:1 / -1" });
  wrap.append(el("div", { class: "row", style: "margin:0 0 8px;gap:7px" },
    [provChip("illustrative", "narrative arc"), el("span", { class: "muted small", text: `${shown.length} of ${TIMELINE.length} milestones` })]));
  if (!shown.length) { wrap.append(note("no milestones match the current filter.", false)); grid.append(wrap); }
  else {
    shown.forEach((e, i) => wrap.append(timelineRow(ctx, e, i === shown.length - 1)));
    grid.append(wrap);
  }

  // results column: honest arc summary + verified instrument anchors
  renderArcSummary(res);
  renderAnchors(res);
  res.append(expl("How to read a status",
    CLASSIFICATION.map((c) => `${c.t.toUpperCase()} — ${c.d}`).join("   ·   ")));
}

function timelineRow(ctx, e, last) {
  const col = TL_COL[e.status] || COL.mut;
  const neg = e.status === "negative", corr = isCorrection(e);
  // card emphasis: negatives red, corrections purple, everything else status-tinted
  const edge = neg ? "var(--bad)" : corr ? "var(--accent3)" : col;
  const card = el("div", { class: "card", style: `border-left:3px solid ${edge};flex:1` });

  const kicker = neg
    ? el("span", { style: "color:var(--bad);font-weight:700;font-size:8.5px;letter-spacing:.9px", text: "NEGATIVE RESULT" })
    : corr
      ? el("span", { style: "color:var(--accent3);font-weight:700;font-size:8.5px;letter-spacing:.9px", text: "CORRECTION" })
      : null;
  card.append(el("div", { class: "atlas-head" }, [
    el("div", { class: "row", style: "margin:0;gap:7px" }, [el("span", { class: "pill", text: e.phase }), kicker]),
    statusBadge(e.status),
  ]));
  card.append(el("div", { class: "atlas-title", text: e.title }));
  card.append(el("div", { class: "atlas-method", text: e.note }));
  if (e.lab) card.append(handoffFoot(ctx, e));

  const dot = el("span", { style: `width:12px;height:12px;border-radius:50%;background:${col};margin-top:14px;flex:none;box-shadow:0 0 0 3px rgba(8,12,18,.9),0 0 0 4px ${col}55` });
  const spine = el("div", { style: "display:flex;flex-direction:column;align-items:center;width:14px;flex:none" }, [dot]);
  if (!last) spine.append(el("div", { style: "flex:1;width:2px;background:var(--line2);margin-top:4px" }));
  return el("div", { style: "display:flex;gap:11px;align-items:stretch;margin-bottom:11px" }, [spine, card]);
}

// a status chip coloured by the CLASSIFICATION vocabulary (uses the badge CSS)
function statusBadge(status) {
  const c = CLS[status];
  if (!c) return badge(status);
  return el("span", { class: "badge " + c.cls, title: c.d, text: c.t });
}

// hand-off exactly like the findings cards: set ctx.handoff, click the nav item.
function handoffFoot(ctx, e) {
  const foot = el("div", { class: "atlas-foot muted small", style: "margin-top:2px" });
  const nav = document.querySelector(`.navitem[data-lab="${e.lab}"]`);
  if (nav) {
    const link = el("span", { style: "cursor:pointer;color:var(--accent)", text: `↳ open the ${e.lab} lab` });
    link.addEventListener("click", (ev) => {
      ev.stopPropagation();
      ctx.handoff = { lab: e.lab, params: e.params || {} };
      nav.click();
    });
    foot.append(link);
  } else {
    foot.append(el("span", { text: `↳ ${e.lab} lab (needs the engine / not loaded)` }));
  }
  return foot;
}

function renderArcSummary(res) {
  res.append(h("The arc"));
  const c = countByStatus(TIMELINE);
  const corr = TIMELINE.filter(isCorrection).length;
  const rows = [
    ["milestones", String(TIMELINE.length), null],
    ["independently verified", String(c.verified || 0), "var(--good)"],
    ["negative results", String(c.negative || 0), "var(--bad)"],
    ["corrections kept", String(corr), "var(--accent3)"],
    ["preliminary / inconclusive", String((c.preliminary || 0) + (c.inconclusive || 0)), "var(--warn)"],
    ["open / not yet tested", String(c.not_tested || 0), "var(--accent2)"],
  ];
  for (const [label, val, color] of rows) {
    res.append(el("div", { class: "datum" }, [
      el("span", { class: "d-label", text: label }),
      el("span", { class: "d-val", style: color ? `color:${color}` : "", text: val }),
    ]));
  }
  res.append(note("Negatives and corrections are counted, not buried — that is the point of this view.", false));
}

function renderAnchors(res) {
  res.append(h("Verified instrument anchors"));
  if (!metro) { res.append(el("div", { class: "note", text: "loading data/metrology.json…" })); return; }
  res.append(el("div", { class: "muted small", style: "margin-bottom:4px", text: "Fresh-campaign numbers, read from metrology.json:" }));
  for (const [path, label] of ANCHORS) {
    const node = datum(metro, path);
    if (!node) continue;
    res.append(el("div", { class: "datum" }, [
      el("span", { class: "d-label", text: label }),
      el("span", { class: "row", style: "margin:0;gap:6px;flex:none" }, [
        el("span", { class: "d-val hi", text: fmtNum(node.v) + (UNIT[path] || "") }),
        provChip(node.prov),
      ]),
    ]));
  }
}

// ============================== FINDINGS VIEW ================================ //
function renderFindings(ctx, grid, res) {
  const q = query.trim().toLowerCase();
  const matchQ = (f) => !q || (f.t + f.m + f.r).toLowerCase().includes(q);
  const qSet = FINDINGS.filter(matchQ);
  const items = qSet.filter((f) => fFilter === "all" || f.s === fFilter);

  const barHost = makePlot(grid, "atlas-fn-dist", true);
  statusBar(barHost, countByStatus(qSet, "s"), FN_ORDER, FN_COL, "Finding evidence by type");

  if (!items.length) { grid.append(el("div", { class: "note", text: "no findings match", style: "grid-column:1 / -1" })); }
  for (const f of items) {
    const card = el("div", { class: "atlas-card" }, [
      el("div", { class: "atlas-head" }, [el("span", { class: "atlas-title", text: f.t }), badge(BADGE[f.s])]),
      el("div", { class: "atlas-method", text: f.m }),
      el("div", { class: "atlas-result", text: f.r }),
      el("div", { class: "atlas-foot muted small", text: `↳ ${f.lab} · ${f.preset}` }),
    ]);
    card.addEventListener("click", () => {
      ctx.handoff = { lab: f.lab, params: f.p || {} };     // target lab applies these on activate
      const s = document.getElementById("preset-select"); if (s) { s.value = f.preset; s.dispatchEvent(new Event("change")); }
      const nav = document.querySelector(`.navitem[data-lab="${f.lab}"]`); if (nav) nav.click();
    });
    grid.append(card);
  }

  // legend counts in the results column
  res.append(h("Evidence legend"));
  const counts = countByStatus(FINDINGS, "s");
  for (const [kind, n] of [["measured", counts.measured], ["simulation", counts.simulation], ["negative", counts.negative], ["partial", counts.partial]]) {
    res.append(el("div", { class: "row" }, [badge(BADGE[kind]), el("span", { class: "muted small", text: `${kind} ${n || 0}` })]));
  }
  res.append(note("Negative results are first-class here — a negative with a mechanism is the project's strongest material.", false));
  res.append(expl("What the tags mean",
    "measured = reproduced on real data · simulation = controlled client-side model / positive-negative control · negative = tested and did not hold (mechanism identified) · partial = measured once, not yet robustly reproduced."));
}

// ============================== shared plot ================================== //
function statusBar(host, counts, order, colors, title) {
  const xs = order.map((s) => counts[s] || 0);
  const labels = order.map((s) => s.replace(/_/g, " "));
  draw(host, [{
    type: "bar", orientation: "h", x: xs, y: labels,
    marker: { color: order.map((s) => colors[s]), line: { width: 0 } },
    text: xs.map((v) => (v ? String(v) : "")), textposition: "outside", cliponaxis: false,
    hovertemplate: "%{y}: %{x}<extra></extra>",
  }], baseLayout(title, {
    margin: { l: 108, r: 18, t: 32, b: 34 }, bargap: 0.45,
    xaxis: { title: "entries", gridcolor: "#1b2836", zerolinecolor: "#2d4053", dtick: 1, rangemode: "tozero", tickfont: { color: "#6b7f93", size: 9 } },
    yaxis: { autorange: "reversed", automargin: true, tickfont: { color: "#9fb2c4", size: 10 } },
  }));
}

function fmtNum(v) {
  if (Array.isArray(v)) return v.map((x) => fmtNum(x)).join("–");
  if (typeof v !== "number") return String(v);
  const a = Math.abs(v);
  if (a !== 0 && (a < 0.01 || a >= 1e4)) return v.toExponential(2);
  if (a < 1) return v.toFixed(2);
  if (a < 100) return v.toFixed(a < 10 ? 2 : 1);
  return Math.round(v).toString();
}
