import { el, clear, slider, segmented, metric, kv, h, note, expl } from "../ui.js";
import { draw, baseLayout, makePlot, scene3dLayout, COL } from "../plot.js";
import { addSource } from "../scene.js";
import * as THREE from "three";

let mode = "real";
// synthetic state
let n = 60, azLo = 200, azHi = 320, elHi = 15, rngHi = 45, seed = 0, picked = null, synthData = null;
// real-capture state
let REAL = null, map = null, layer = null, recvMark = null, cursor = 0, playing = false, timer = null, selIcao = null, trailLayer = null;
let MOUNTED = false;   // true while explorer is the active lab; guards async renders from re-injecting after a fast lab switch
let map3d = null, ac3dLayer = null, follow = false, headingUp = true;
let recordings = null, curRecFile = "dec14.json", showCones = false, showTracks = false;
let acFilter = "", showConflicts = false, conflicts = [], confHorizNM = 3, confVertFt = 1000, panelCtx = null;
let speed = 15, scoreboard = null, typeFilter = null, showSurface = true, tracksDirty = true;
let showAmbig = false, baselineAzDeg = 90, BL_LAM = 12.0;   // WS4: 12λ array baseline + orientation
let showBeam = false, BEAM = null;   // measured beamformer response layer + per-aircraft IQ metrics
// Lab View (first-person from the receiver): look az/el, FOV, antenna height AGL, AR toggle
// pose: pitch=0 (horizon-calibrated to image centre), FOV≈70 (phone prior) — see CALIBRATION.md
let fpAz = 250, fpEl = 0, fpFov = 70, fpAnt = 100, fpAR = true;
let fpEnv = null, fpSky = null, fpSkyAnt = null, fpCanvas = null, fpCtx2 = null, fpDrag = null, fpImg = null, fpHits = [];
let fpStars = null, fpPhase = 0, fpFieldCv = null;
let PINGS = null, fpAllSky = false, fpPings = false, fpSimLive = false, fpMultiCols = null;
let fpRevealStart = 0, fpPrevBeam = false;   // ridge reveal animation (display only)

const wrapDeg = (x) => ((x + 180) % 360 + 360) % 360 - 180;

// MEASURED delay-and-sum beamformer response over azimuth, built from the
// MEASURED inter-channel phase (not the ADS-B position). At each azimuth the
// response is the normalized conventional (delay-and-sum) output of the 2-element
// array: B(az) = 0.5(1 + coh·cos(phi_steer(az,el) − phi_measured)). It peaks
// wherever the steering phase matches what the IQ actually measured — i.e. at the
// 12λ alias azimuths. (el is taken from ADS-B only to slice the az/el cone; the
// phase itself is measured.)
function beamAz(dphiMeasDeg, coh, elDeg, nAz) {
  nAz = nAz || 360; const out = [];
  for (let i = 0; i < nAz; i++) {
    const az = i * 360 / nAz, pr = predDphiDeg(az, elDeg);
    if (pr == null) return out;
    out.push({ az, B: 0.5 * (1 + coh * Math.cos((pr - dphiMeasDeg) * Math.PI / 180)) });
  }
  return out;
}
function beamPeaks(resp, thresh) {
  thresh = thresh == null ? 0.9 : thresh; const n = resp.length, pk = [];
  for (let i = 0; i < n; i++) {
    const a = resp[(i - 1 + n) % n].B, b = resp[i].B, c = resp[(i + 1) % n].B;
    if (b >= a && b >= c && b > thresh) pk.push(resp[i]);
  }
  return pk;
}
function beamColor(t) {   // 0..1 -> dim teal to hot white-cyan (distinct from the yellow geometric cone)
  t = Math.max(0, Math.min(1, t));
  return `rgb(${Math.round(40 + 200 * t)},${Math.round(150 + 105 * t)},${Math.round(170 + 85 * t)})`;
}
function beamInfo(a) { return BEAM && BEAM.per_aircraft ? BEAM.per_aircraft[a.icao] : null; }
// Compact polar plot: measured response (cyan, all alias peaks) vs the theoretical
// array pattern (dashed), with the ADS-B geometric bearing as the yellow ray.
function beamPolar(resp, theory, adsbAz, peaks) {
  const S = 190, c = S / 2, R = c - 20;
  const pol = (az, rad) => [(c + rad * Math.sin(az * Math.PI / 180)).toFixed(1), (c - rad * Math.cos(az * Math.PI / 180)).toFixed(1)];
  const path = (arr, rfn) => arr.map((p, i) => { const q = pol(p.az, rfn(p)); return (i ? "L" : "M") + q[0] + " " + q[1]; }).join(" ") + " Z";
  let s = `<svg viewBox="0 0 ${S} ${S}" width="100%" style="max-width:230px;display:block;margin:6px auto 2px">`;
  for (const f of [0.5, 1]) s += `<circle cx="${c}" cy="${c}" r="${(R * f).toFixed(1)}" fill="none" stroke="#1b2836"/>`;
  for (const d of [["N", 0], ["E", 90], ["S", 180], ["W", 270]]) { const q = pol(d[1], R + 10); s += `<text x="${q[0]}" y="${q[1]}" fill="#6b7f93" font-size="9" text-anchor="middle" dominant-baseline="middle">${d[0]}</text>`; }
  if (theory) s += `<path d="${path(theory, (p) => R * p.B)}" fill="none" stroke="#6b7f93" stroke-width="1" stroke-dasharray="3 3" opacity="0.85"/>`;
  s += `<path d="${path(resp, (p) => R * p.B)}" fill="rgba(79,209,197,0.16)" stroke="#4fd1c5" stroke-width="1.5"/>`;
  const ar = pol(adsbAz, R); s += `<line x1="${c}" y1="${c}" x2="${ar[0]}" y2="${ar[1]}" stroke="#ffd166" stroke-width="1.8"/>`;
  for (const pk of peaks) { const q = pol(pk.az, R * pk.B); s += `<circle cx="${q[0]}" cy="${q[1]}" r="2.6" fill="#7cf2ff" stroke="#0a0f16" stroke-width="0.5"/>`; }
  s += `</svg>`;
  const d = el("div", {}); d.innerHTML = s; return d;
}
// fill/refresh the inspector polar + residual note for aircraft `a` at the current cursor
function renderBeamBox(box, a) {
  const pt = atTime(a.track, cursor), ms = pt && measDphiAt(a, cursor);
  clear(box); box.__t = cursor;
  if (!pt || !ms) { box.append(note("no measured sample within ±3 s of now — scrub to when it was transmitting.", false)); return; }
  const pr = predDphiDeg(pt.az, pt.el);
  const resp = beamAz(ms.dp, ms.co, pt.el, 360), theory = beamAz(pr, 1.0, pt.el, 360), peaks = beamPeaks(resp, 0.9);
  let nd = 999; for (const pk of peaks) { const d = Math.min(Math.abs(pk.az - pt.az), 360 - Math.abs(pk.az - pt.az)); if (d < nd) nd = d; }
  box.append(beamPolar(resp, theory, pt.az, peaks));
  box.append(note(`cyan = measured 2-ch delay-and-sum response (from the IQ) · yellow = ADS-B geometric bearing · dashed = theoretical array pattern. ${peaks.length} alias peaks (12λ); nearest measured peak ${nd.toFixed(1)}° from the ADS-B bearing.`, false));
}
// live refresh of the inspector polar during playback (throttled, no full panel rebuild)
function updateBeamLive() {
  const box = EXPO.beamLive;
  if (!showBeam || !selIcao || !box) return;
  if (!box.isConnected) { EXPO.beamLive = null; return; }
  if (box.__t != null && Math.abs(cursor - box.__t) < 0.25) return;
  const a = REAL && REAL.aircraft.find((x) => x.icao === selIcao); if (!a) return;
  const pt = atTime(a.track, cursor), ms = pt && measDphiAt(a, cursor);
  if (!ms) return;   // hold the last polar between measured samples (no flicker)
  renderBeamBox(box, a);
}
// MEASURED AoA (from the real coherent IQ, baked into the recording): predicted phase
// from the self-cal geometry, the measured phase at a time, and their residual.
function predDphiDeg(azDeg, elDeg) {
  const sc = REAL && REAL.selfcal; if (!sc) return null;
  const er = elDeg * Math.PI / 180, psi = sc.baseline_az_deg * Math.PI / 180;
  const phi = 2 * Math.PI * sc.D_lam * Math.cos(er) * Math.cos(azDeg * Math.PI / 180 - psi) + sc.offset_deg * Math.PI / 180;
  return wrapDeg(phi * 180 / Math.PI);
}
function measDphiAt(a, t) {   // nearest high-coherence measured sample within ±3 s
  if (!a.meas || !a.meas.length) return null;
  let best = null, bd = 3.0;
  for (const s of a.meas) { const dt = Math.abs(s[0] - t); if (dt < bd && s[2] >= 0.4) { bd = dt; best = { dp: s[1], co: s[2] }; } }
  return best;
}
// WS4 — the 12λ ambiguity: wrapped inter-channel phase + every azimuth that shares it.
// phi = 2π·(D/λ)·cos(el)·cos(az − ψ), wrapped to ±180°. Aliases solve the same wrapped phase.
function aliasSet(azDeg, elDeg) {
  const er = (elDeg || 0) * Math.PI / 180, psi = baselineAzDeg * Math.PI / 180;
  const ce = Math.max(1e-3, Math.cos(er)), t0 = azDeg * Math.PI / 180;
  const c0 = Math.cos(t0 - psi), K = BL_LAM * ce;
  const phi = 2 * Math.PI * K * c0;
  const phiw = ((phi + Math.PI) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI) - Math.PI;
  const cands = [];
  for (let m = Math.ceil((-1 - c0) * K); m <= Math.floor((1 - c0) * K); m++) {
    const rhs = c0 + m / K;
    if (Math.abs(rhs) > 1) continue;
    const d = Math.acos(rhs);
    for (const s of [1, -1]) cands.push((((psi + s * d) * 180 / Math.PI) % 360 + 360) % 360);
  }
  cands.sort((a, b) => a - b);
  const uniq = [];
  for (const c of cands) { const last = uniq[uniq.length - 1]; if (last == null || Math.min(Math.abs(c - last), 360 - Math.abs(c - last)) > 0.5) uniq.push(c); }
  const trueAz = ((azDeg % 360) + 360) % 360;
  let gap = 360; for (const c of uniq) { const d = Math.min(Math.abs(c - trueAz), 360 - Math.abs(c - trueAz)); if (d > 0.5 && d < gap) gap = d; }
  return { phiDeg: phiw * 180 / Math.PI, candidates: uniq, trueAz, gap };
}
const TYPE_COLOR = { "Heavy jet": "#ef6f9f", "Large jet": "#5aa9ff", "Small jet": "#4fd1c5", "Light": "#5fd38a", "Rotary": "#f2b45b", "High-perf": "#b07bff", "Unknown": "#6b7f93" };
function passType(a) { return !typeFilter || typeFilter.has(a.type || "Unknown"); }
const RX = [41.88279, -87.64671]; // receiver (Skybridge, West Loop high-rise); replaced from data on load

export const explorerLab = {
  id: "explorer", name: "Recording Explorer", icon: "⎙", tag: "measured data",
  mode: "plots", params: {},

  panel(ctx) {
    panelCtx = ctx; MOUNTED = true;
    const p = clear(ctx.els.params);
    p.append(el("div", { class: "lab-title", text: "Recording Explorer" }));
    p.append(el("div", { class: "lab-desc", text: "Replay a real ADS-B capture on the map, or browse a synthetic traffic scene. Positions, callsigns, altitude, az/el and range — click any aircraft to inspect it." }));
    p.append(h("Source"));
    p.append(segmented([{ value: "real", label: "2D map" }, { value: "real3d", label: "3D" }, { value: "labview", label: "Lab View" }, { value: "synthetic", label: "Synthetic" }], mode,
      (v) => { mode = v; stopPlay(); this.panel(ctx); this.update(ctx); }));

    if (mode === "real" || mode === "real3d" || mode === "labview") {
      p.append(h("Recording"));
      const rd = el("select", {}, (recordings || []).map((r) =>
        el("option", { value: r.file, ...(r.file === curRecFile ? { selected: "" } : {}) }, [`${r.title}  ·  ${r.n_aircraft}✈`])));
      rd.addEventListener("change", () => { curRecFile = rd.value; loadRecording(ctx, this); });
      p.append(el("div", { class: "field" }, [el("label", {}, ["Capture"]), rd]));

      if (mode === "labview") {
        p.append(h("Camera (from the receiver)"));
        p.append(slider("Look azimuth", { min: 0, max: 359, step: 1, value: fpAz, unit: "°" }, (v) => { fpAz = v; fpRender(); }));
        p.append(slider("Look elevation", { min: -8, max: 60, step: 1, value: fpEl, unit: "°" }, (v) => { fpEl = v; fpRender(); }));
        p.append(slider("Field of view", { min: 25, max: 110, step: 1, value: fpFov, unit: "°" }, (v) => { fpFov = v; fpRender(); }));
        p.append(slider("Antenna height", { min: 20, max: 180, step: 5, value: fpAnt, unit: "m AGL" }, (v) => { fpAnt = v; fpSky = null; fpRender(); }));
        p.append(el("div", { class: "row" }, [
          (() => { const b = el("button", { class: "btn sm" + (fpAR ? " on" : ""), text: "AR skyline" }); b.addEventListener("click", () => { fpAR = !fpAR; b.className = "btn sm" + (fpAR ? " on" : ""); ensureFpImg().then(fpRender); }); return b; })(),
          (() => { const b = el("button", { class: "btn sm" + (fpAllSky ? " on" : ""), text: "Multi-aircraft" }); b.addEventListener("click", () => { fpAllSky = !fpAllSky; b.className = "btn sm" + (fpAllSky ? " on" : ""); fpRender(); }); return b; })(),
          (() => { const b = el("button", { class: "btn sm" + (fpPings ? " on" : ""), text: "Radar pings" }); b.addEventListener("click", () => { fpPings = !fpPings; b.className = "btn sm" + (fpPings ? " on" : ""); fpRender(); }); return b; })(),
        ]));
        p.append(el("div", { class: "row" }, [
          (() => { const b = el("button", { class: "btn sm" + (fpSimLive ? " on" : ""), text: "▶ Simulated live" }); b.addEventListener("click", () => { fpSimLive = !fpSimLive; b.className = "btn sm" + (fpSimLive ? " on" : ""); if (fpSimLive) { speed = 1; if (!playing) startPlay(ctx); } fpRender(); }); return b; })(),
          (() => { const b = el("button", { class: "btn sm", text: "Live hardware ✖", title: "not implemented — no lab SDR link", disabled: "" }); b.style.opacity = ".45"; b.style.cursor = "not-allowed"; return b; })(),
        ]));
        p.append(note("Simulated live streams the recorded IQ through the same per-frame source interface a real SDR would feed (at 1×) — it is NOT live hardware reception; there is no link to the lab radio. AR skyline overlays an approximate-pose lab-window frame: the camera is ~level (horizon sits at frame centre; ±2–3°, no camera intrinsics), and heading/FOV are approximate (no landmarks/EXIF) — see CALIBRATION.md; synthetic-sky mode is exact. Multi-aircraft shows the selected plane plus a few others in distinct colours (not every aircraft at once). Radar pings flash each aircraft at its REAL elicited-reply times (ATC radar ~13 RPM, measured). On-screen intensity is sharpened for legibility only — the beamformer output B(az,el) is unmodified.", false));
      }

      p.append(h("Overlays"));
      const tog = (label, get, set) => { const b = el("button", { class: "btn sm" + (get() ? " on" : ""), text: label }); b.addEventListener("click", () => { set(!get()); b.className = "btn sm" + (get() ? " on" : ""); refreshOverlays(); }); return b; };
      p.append(el("div", { class: "row" }, [
        tog("Bearing cones", () => showCones, (v) => showCones = v),
        tog("Tracks", () => showTracks, (v) => showTracks = v),
        tog("Conflicts", () => showConflicts, (v) => { showConflicts = v; if (v) computeScoreboard(); this.panel(ctx); }),
        tog("Surface", () => showSurface, (v) => showSurface = v),
        tog("12λ aliases", () => showAmbig, (v) => {
          showAmbig = v; this.panel(ctx);
          if (v && selIcao && REAL) { const a = REAL.aircraft.find((x) => x.icao === selIcao); const pt = a && atTime(a.track, cursor); if (pt) fitFanView(pt); }
          refreshOverlays();
        }),
        tog("Measured beam", () => showBeam, (v) => { showBeam = v; this.panel(ctx); refreshOverlays(); }),
      ]));
      if (showBeam) {
        p.append(note("Measured beam draws the 2-channel delay-and-sum response computed from the actual inter-channel phase in the IQ (cyan fan + peaks) for the selected aircraft — distinct from the yellow geometric cone (ADS-B position). Its peaks are the 12λ alias azimuths the array truly cannot separate; the array geometry is self-calibrated against the fleet, but each aircraft's phase is measured independently (no per-aircraft position snapping). Select an aircraft to see its polar response + combining gain.", false));
      }
      if (showAmbig) {
        p.append(slider("Array baseline azimuth", { min: 0, max: 180, step: 5, value: baselineAzDeg, unit: "°" },
          (v) => { baselineAzDeg = v; refreshOverlays(); }));
        p.append(note(`With the ~3.28 m (12 λ) baseline, the wrapped inter-channel phase maps to ~${Math.round(4 * BL_LAM)} azimuths — blind bearing can't tell them apart. Select an aircraft to see its alias fan; ADS-B (or the camera) picks the real one. Set the baseline azimuth to your array's true orientation.`, false));
      }
      if (REAL && REAL.n_surface) {
        const apt = {}; for (const s of REAL.surface) { const k = s.airport || "other"; apt[k] = (apt[k] || 0) + 1; }
        p.append(note(`${REAL.n_surface} surface transmitters decoded (${Object.entries(apt).map(([k, v]) => `${v} ${k}`).join(", ")}) — taxiing/stationary ground traffic from surface-position messages (TC 5–8). Green = moving, grey = parked.`, false));
      }
      if (showConflicts) {
        p.append(h("Conflict thresholds"));
        let rsc = null;
        const onThresh = () => { clearTimeout(rsc); rsc = setTimeout(() => { computeScoreboard(); this.panel(ctx); }, 350); refreshOverlays(); };
        p.append(slider("Horizontal", { min: 1, max: 10, step: 0.5, value: confHorizNM, unit: "NM", fmt: (v) => (+v).toFixed(1) }, (v) => { confHorizNM = v; onThresh(); }));
        p.append(slider("Vertical", { min: 500, max: 3000, step: 100, value: confVertFt, unit: "ft" }, (v) => { confVertFt = v; onThresh(); }));
        if (scoreboard) {
          p.append(h("Scoreboard · whole replay"));
          p.append(el("div", { class: "metric-grid" }, [
            metric("Close pairs", String(scoreboard.total), { cls: scoreboard.total ? "m-warn" : "m-good", sub: `ever ≤ ${confHorizNM} NM / ${confVertFt} ft` }),
            metric("Closest", scoreboard.closest ? `${scoreboard.closest.hNM.toFixed(1)} NM` : "—", { cls: "m-bad", sub: scoreboard.closest ? `${scoreboard.closest.a} ⇄ ${scoreboard.closest.b}` : "none" }),
          ]));
          if (scoreboard.closest) p.append(note(`Closest pass: ${scoreboard.closest.a} ⇄ ${scoreboard.closest.b}, ${scoreboard.closest.hNM.toFixed(1)} NM / ${Math.round(scoreboard.closest.vFt)} ft, at ${fmtT(scoreboard.closest.t)}. Scanned every ${scoreboard.step}s across the ${Math.round(REAL.duration_s)}s replay.`, false));
        }
        const confHdr = h("Close now", "0");
        const confBox = el("div", {});
        EXPO.confHdr = confHdr; EXPO.confList = confBox;
        p.append(confHdr, confBox);
        renderConfList();
      } else {
        p.append(note("Bearing cones draw the direction to each aircraft from the receiver — computed from its decoded ADS-B position — with the wedge width set to the array's own ±4.8° resolution at 12 λ. Not a phase-measured AoA. Conflicts flags aircraft pairs converging within the thresholds.", false));
      }

      if (REAL) {
        // aircraft-type filter
        const typeCounts = {};
        for (const a of REAL.aircraft) { const t = a.type || "Unknown"; typeCounts[t] = (typeCounts[t] || 0) + 1; }
        const types = Object.keys(typeCounts).sort((x, y) => typeCounts[y] - typeCounts[x]);
        if (types.length > 1) {
          const applyTypes = () => { if (showConflicts) computeScoreboard(); this.panel(ctx); refreshOverlays(); };
          const nOn = types.filter((t) => typeFilter.has(t)).length;
          p.append(h("Aircraft type", `${nOn}/${types.length}`));
          const chips = el("div", { class: "row" });
          for (const t of types) {
            const on = typeFilter.has(t);
            const chip = el("button", { class: "type-chip" + (on ? " on" : ""), title: `${typeCounts[t]} aircraft` }, [
              el("i", { style: `background:${TYPE_COLOR[t] || "#6b7f93"}` }), `${t} ${typeCounts[t]}`]);
            chip.addEventListener("click", () => { on ? typeFilter.delete(t) : typeFilter.add(t); applyTypes(); });
            chips.append(chip);
          }
          p.append(chips);
          p.append(el("div", { class: "row" }, [
            el("button", { class: "btn sm", text: "All", onclick: () => { typeFilter = new Set(types); applyTypes(); } }),
            el("button", { class: "btn sm", text: "None", onclick: () => { typeFilter = new Set(); applyTypes(); } }),
          ]));
        }
        if (selIcao) {
          const a = REAL.aircraft.find((x) => x.icao === selIcao);
          const pt = a && atTime(a.track, cursor);
          if (a) {
            p.append(h("Selected"));
            const spd = trackSpeed(a, cursor), climb = trackClimb(a, cursor);
            p.append(kv([
              ["flight", a.callsign || "—"], ["ICAO", a.icao], ["type", a.type || "Unknown"],
              ["altitude", pt ? `${Math.round(pt.alt / 0.3048).toLocaleString()} ft` : "—"],
              ["ground speed", spd != null ? `${Math.round(spd)} kt` : "—"],
              ["track", pt ? `${Math.round(pt.hdg || 0)}°` : "—"],
              ["climb", climb != null ? `${climb > 0 ? "+" : ""}${Math.round(climb)} ft/min` : "—"],
              ["bearing from RX", pt ? `${pt.az.toFixed(1)}°  ·  el ${pt.el.toFixed(1)}°` : "—"],
              ["range", pt ? `${pt.rng.toFixed(1)} km` : "—"],
              ["seen", `${fmtT(a.track[0].t)}–${fmtT(a.track[a.track.length - 1].t)}`],
            ]));
            if (pt) {   // WS4: 12λ wrapped phase + how many azimuths are indistinguishable
              const al = aliasSet(pt.az, pt.el);
              p.append(el("div", { class: "metric-grid" }, [
                metric("12λ phase φ", al.phiDeg.toFixed(1) + "°", { sub: "wrapped inter-channel", cls: "m-accent" }),
                metric("Blind candidates", String(al.candidates.length), { sub: `aliases of this bearing`, cls: "m-bad" }),
              ]));
              p.append(note(`Blind bearing from the 12 λ phase alone is ${al.candidates.length}-way ambiguous (nearest alias ${al.gap.toFixed(1)}° away). ADS-B fixes the true bearing at ${al.trueAz.toFixed(1)}°. Turn on "12λ aliases" to see the fan on the map.`, false));
              // MEASURED AoA from the real coherent IQ (if this recording carries it)
              const ms = measDphiAt(a, cursor), pr = predDphiDeg(pt.az, pt.el);
              if (ms && pr != null) {
                const resid = wrapDeg(ms.dp - pr);
                p.append(h("Measured AoA (real coherent IQ)"));
                p.append(el("div", { class: "metric-grid" }, [
                  metric("Measured φ", ms.dp.toFixed(0) + "°", { sub: `coherence ${ms.co.toFixed(2)}`, cls: "m-good" }),
                  metric("Predicted φ", pr.toFixed(0) + "°", { sub: "from ADS-B + self-cal" }),
                  metric("Residual", (resid >= 0 ? "+" : "") + resid.toFixed(0) + "°", { sub: "measured − predicted", cls: Math.abs(resid) > 30 ? "m-bad" : "m-good" }),
                  metric("Fleet residual", (REAL.selfcal ? REAL.selfcal.residual_rms_deg.toFixed(0) : "—") + "°", { sub: "RMS, all aircraft", cls: "m-warn" }),
                ]));
                p.append(note(`This is the ACTUAL inter-channel phase our 2-channel array measured for ${a.callsign || a.icao} at this instant — not geometry. It tracks the ADS-B-predicted phase but with a ~${REAL.selfcal ? REAL.selfcal.residual_rms_deg.toFixed(0) : "80"}° RMS residual floor (multipath + calibration): the fundamental reason a 2-ch 12λ array can't do precise blind AoA, and why ADS-B/optical ground truth is needed.`, false));
                // measured beamformer response (polar) — updates live during playback
                p.append(h("Measured beamformer response"));
                const beamBox = el("div", {});
                p.append(beamBox); EXPO.beamLive = beamBox;
                renderBeamBox(beamBox, a);
                const bi = beamInfo(a);
                if (bi) {
                  p.append(el("div", { class: "metric-grid" }, [
                    metric("Combining gain", (bi.gain_db >= 0 ? "+" : "") + bi.gain_db.toFixed(1) + " dB", { sub: "delay-and-sum vs best ch", cls: bi.gain_db > 0.5 ? "m-good" : "m-warn" }),
                    metric("MRC gain", (bi.mrc_gain_db >= 0 ? "+" : "") + bi.mrc_gain_db.toFixed(1) + " dB", { sub: "SNR-weighted (adaptive)" }),
                    metric("Ch. imbalance", (bi.imbalance_db >= 0 ? "+" : "") + bi.imbalance_db.toFixed(1) + " dB", { sub: "ch2 − ch1 power", cls: Math.abs(bi.imbalance_db) > 6 ? "m-bad" : "m-good" }),
                    metric("Best SNR", bi.best_snr_db.toFixed(0) + " dB", { sub: `${bi.n} bursts measured` }),
                  ]));
                  p.append(note(`Coherently combining both antennas toward the measured bearing gives ${(bi.gain_db >= 0 ? "+" : "")}${bi.gain_db.toFixed(1)} dB over the better single channel (SNR-weighted MRC would give ${(bi.mrc_gain_db >= 0 ? "+" : "")}${bi.mrc_gain_db.toFixed(1)} dB). Limited by the ${Math.abs(bi.imbalance_db).toFixed(0)} dB inter-channel amplitude imbalance. Measured from the raw IQ.`, false));
                }
              } else if (a.meas && a.meas.length) {
                p.append(note(`Measured coherent-IQ phase exists for this aircraft (${a.meas.length} samples) but none within ±3 s of now — scrub to when it was transmitting.`, false));
              }
            }
          }
        }
        const q = acFilter.trim().toLowerCase();
        const shownList = REAL.aircraft.filter((a) => passType(a) && (!q || (a.callsign + " " + a.icao + " " + (a.type || "")).toLowerCase().includes(q)));
        p.append(h("Aircraft (click to follow)", `${shownList.length}/${REAL.aircraft.length}`));
        const search = el("input", { type: "text", placeholder: "search callsign / ICAO…", value: acFilter, style: "width:100%;margin-bottom:6px" });
        search.addEventListener("input", () => { acFilter = search.value; this.panel(ctx); const s2 = document.querySelector('#panel-params input[placeholder^="search callsign"]'); if (s2) { s2.focus(); s2.setSelectionRange(s2.value.length, s2.value.length); } });
        p.append(search);
        shownList.forEach((a) => {
          const up = !!atTime(a.track, cursor);
          const row = el("div", { class: "list-item" + (selIcao === a.icao ? " sel" : ""), style: up ? "" : "opacity:.5" }, [
            el("span", { class: "dot", style: `background:${up ? altColor(atTime(a.track, cursor).alt) : "#3a4a5a"};box-shadow:none` }),
            el("span", { class: "nm", text: a.callsign || a.icao }),
            el("span", { class: "muted small", text: `${a.icao} · ${a.n} pts` }),
          ]);
          row.addEventListener("click", () => { selIcao = a.icao; follow = true; syncFollowBtn(); focusAircraft(a); this.panel(ctx); refreshOverlays(); });
          p.append(row);
        });
      } else {
        p.append(note("loading capture…", false));
      }
    } else {
      const sl = (setter, label, o) => p.append(slider(label, o, setter));
      p.append(h("Traffic box"));
      sl((v) => { n = v; this.update(ctx); }, "Aircraft", { min: 8, max: 120, step: 2, value: n });
      sl((v) => { azLo = v; this.update(ctx); }, "Az from", { min: 0, max: 360, step: 5, value: azLo, unit: "°" });
      sl((v) => { azHi = v; this.update(ctx); }, "Az to", { min: 0, max: 360, step: 5, value: azHi, unit: "°" });
      sl((v) => { elHi = v; this.update(ctx); }, "Max elevation", { min: 3, max: 40, step: 1, value: elHi, unit: "°" });
      sl((v) => { rngHi = v; this.update(ctx); }, "Max range", { min: 15, max: 80, step: 1, value: rngHi, unit: "km" });
      if (picked != null && synthData) {
        const a = synthData.aircraft[picked];
        if (a) {
          p.append(h("Selected: " + a.id));
          p.append(kv([["azimuth", a.az.toFixed(1) + " °"], ["elevation", a.el.toFixed(1) + " °"],
            ["range", a.range_km.toFixed(1) + " km"], ["carrier Δf", a.cfo_khz.toFixed(1) + " kHz"], ["RSSI", a.rssi_db.toFixed(1) + " dB"]]));
          p.append(el("button", { class: "btn sm", text: "↗ Import into scene", onclick: () => { const s = addSource(); s.az_deg = a.az; s.el_deg = a.el; s.range_m = a.range_km * 1000; ctx.setStatus(`imported ${a.id} as a scene source`); } }));
        }
      }
    }
  },

  deactivate() { MOUNTED = false; teardownMap(); },

  async update(ctx) {
    if (mode === "real") return this.updateReal(ctx);
    if (mode === "real3d") return this.updateReal3d(ctx);
    if (mode === "labview") return this.updateLabView(ctx);
    return this.updateSynth(ctx);
  },

  async updateLabView(ctx) {
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    teardownMap();
    const ok = await ensureData(ctx, this);
    if (!MOUNTED) return;   // switched away mid-fetch — don't paint over the new lab
    if (!ok) { res.append(note("could not load capture", true)); return; }
    await ensureEnv();
    if (fpAR) await ensureFpImg();
    if (!MOUNTED) return;   // switched away during env/image load
    const host = el("div", { class: "map-host", id: "ex-fp", style: "position:relative;overflow:hidden" });
    const canvas = el("canvas", { class: "fp-canvas", style: "width:100%;height:100%;display:block;cursor:grab;background:#0a1830" });
    const badge = el("div", { class: "map-badge", html: `<b>Lab View · first-person from the receiver</b><br>${REAL.title || "capture"} · <span style="color:#f2b45b">▶ RECORDED IQ PLAYBACK — not live</span> · drag to look around` });
    const ctrl = el("div", { class: "map-ctrl" });
    const play = el("button", { class: "btn", text: playing ? "⏸" : "▶" });
    const tslide = el("input", { type: "range", min: 0, max: Math.ceil(REAL.duration_s), step: 1, value: cursor });
    const tlabel = el("span", { class: "tlabel", text: fmtT(cursor) });
    play.addEventListener("click", () => { playing ? stopPlay() : startPlay(ctx); play.textContent = playing ? "⏸" : "▶"; });
    tslide.addEventListener("input", () => { cursor = +tslide.value; tlabel.textContent = fmtT(cursor); fpRender(); });
    ctrl.append(play, tslide, tlabel, speedSelect());
    host.append(canvas, badge, ctrl); grid.append(host);
    const fsBtn = el("button", { class: "btn sm", text: "⛶ Fullscreen", title: "fullscreen presentation" });
    fsBtn.style.cssText = "position:absolute;top:10px;right:12px;z-index:6";
    fsBtn.addEventListener("click", () => { if (document.fullscreenElement) document.exitFullscreen(); else host.requestFullscreen().catch(() => {}); });
    host.append(fsBtn);
    const onFS = () => { fsBtn.textContent = document.fullscreenElement ? "⛶ Exit" : "⛶ Fullscreen"; setTimeout(() => { fpResize(); fpRender(); }, 80); };
    document.addEventListener("fullscreenchange", onFS); EXPO.fpFS = onFS;
    fpCanvas = canvas; fpCtx2 = canvas.getContext("2d");
    EXPO.tslide = tslide; EXPO.tlabel = tlabel; EXPO.play = play;
    canvas.addEventListener("mousedown", (e) => { fpDrag = { x: e.clientX, y: e.clientY, az: fpAz, el: fpEl, moved: 0 }; canvas.style.cursor = "grabbing"; });
    window.addEventListener("mousemove", onFpMove); window.addEventListener("mouseup", () => { if (fpDrag) { const wasDrag = fpDrag.moved > 4; fpDrag = null; if (fpCanvas) fpCanvas.style.cursor = "grab"; } });
    canvas.addEventListener("click", onFpClick);
    const ro = new ResizeObserver(() => { fpResize(); fpRender(); }); ro.observe(host); EXPO.fpRO = ro;
    renderFn = fpRender;
    setTimeout(() => { fpResize(); fpRender(); }, 50);
    if (!playing) { startPlay(ctx); play.textContent = "⏸"; }
    res.append(h("Lab View"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Camera", "at receiver", { cls: "m-accent", sub: `Skybridge · ~${fpAnt} m AGL` }),
      metric("Source", fpAR ? "AR photo" : "synthetic sky", { sub: fpAR ? "approx pose · recorded" : "real near skyline" }),
    ]));
    res.append(note("First-person view FROM the receiver's antenna. Aircraft sit at their reported az/el against the real near-building skyline (706 OSM footprints ≤750 m). The measured 2-channel beamformer response is projected onto the sky as cyan iso-phase arcs — every point on an arc shares the measured inter-channel phase, so the aircraft could be anywhere along it (the 12λ ambiguity, shown not hidden). Yellow = the geometric ADS-B bearing. RECORDED playback; live SDR streaming is architected but not implemented.", false));
    res.append(expl("How Lab View projects the sky",
      "A pinhole camera at the receiver (look az/el + FOV) maps each world direction (az,el) to the screen. Aircraft use their decoded az/el; the skyline is built from real building heights/distances (elevation = atan((h−antenna)/range)). The beam arcs solve φ_steer(az,el)=measured-phase for every alias of the 12λ baseline, so they are the true measured-response loci — not a single picked bearing."));
  },

  async updateReal3d(ctx) {
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    teardownMap();
    const ok = await ensureData(ctx, this);
    if (!MOUNTED) return;   // switched away mid-fetch — don't paint over the new lab
    if (!ok) { res.append(note("could not load capture", true)); return; }
    const host = el("div", { class: "map-host", id: "ex-map3d" });
    const badge = el("div", { class: "map-badge", html: `<b>${REAL.title || "ADS-B capture"} · 3D</b><br>${REAL.n_heard || REAL.n_aircraft} heard · ${REAL.n_aircraft} mapped · click a flight to follow it` });
    const ctrl = el("div", { class: "map-ctrl" });
    const play = el("button", { class: "btn", text: "⏸" });
    const tslide = el("input", { type: "range", min: 0, max: Math.ceil(REAL.duration_s), step: 1, value: cursor });
    const tlabel = el("span", { class: "tlabel", text: fmtT(cursor) });
    play.addEventListener("click", () => { playing ? stopPlay() : startPlay(ctx); play.textContent = playing ? "⏸" : "▶"; });
    tslide.addEventListener("input", () => { cursor = +tslide.value; tlabel.textContent = fmtT(cursor); if (map3d) map3d.triggerRepaint(); });
    ctrl.append(play, tslide, tlabel, speedSelect()); host.append(badge, ctrl, altLegend(), followButton(), conflictBadge(), timelineStrip()); grid.append(host);
    EXPO.tslide = tslide; EXPO.tlabel = tlabel; EXPO.play = play;

    map3d = new maplibregl.Map({
      container: host, style: STYLE_3D, center: [RX[1], RX[0]],
      zoom: 13.4, pitch: 62, bearing: 24, antialias: true, attributionControl: true, maxPitch: 82,
    });
    window.__m3 = map3d;
    map3d.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-left");
    map3d.on("style.load", () => {
      try {
        map3d.setSky({ "sky-color": "#0e2d52", "horizon-color": "#9fb6cc", "fog-color": "#cfd8df",
          "sky-horizon-blend": 0.7, "horizon-fog-blend": 0.5, "fog-ground-blend": 0.3, "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 8, 0.9, 14, 0.4] });
      } catch (e) {}
      new maplibregl.Marker({ color: "#4fd1c5" }).setLngLat([RX[1], RX[0]]).setPopup(new maplibregl.Popup().setText("receiver")).addTo(map3d);
      add3dOverlaySources(map3d);
      ac3dLayer = aircraftLayer();
      map3d.addLayer(ac3dLayer);
      renderFn = () => { if (map3d) { update3dOverlays(); drawTimeline(); updateBeamLive(); map3d.triggerRepaint(); } };
      update3dOverlays();
      if (!playing) startPlay(ctx);
      map3d.triggerRepaint();
    });
    res.append(h("3D airspace"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Buildings", "3-D", { cls: "m-accent", sub: "OpenFreeMap" }),
      metric("Aircraft", String(REAL.n_aircraft), { sub: "at true altitude" }),
    ]));
    res.append(note("Drag to orbit · right-drag to tilt. Planes are placed at their decoded barometric altitude, so they float above the extruded city. Tiles & buildings load from OpenFreeMap (online).", false));
    res.append(expl("How the 3D is built",
      "The basemap is MapLibre GL with OpenFreeMap vector tiles; building footprints are extruded to their tagged heights. A three.js custom layer projects each aircraft to its (lon, lat, altitude) in the map's mercator frame every frame, so the RF-decoded positions render as real 3-D traffic over the real skyline."));
  },

  async updateReal(ctx) {
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    teardownMap();
    const ok = await ensureData(ctx, this);
    if (!MOUNTED) return;   // switched away mid-fetch — don't paint over the new lab
    if (!ok) { res.append(note("could not load capture", true)); return; }
    // map host
    const host = el("div", { class: "map-host", id: "ex-map" });
    const badge = el("div", { class: "map-badge", html: `<b>${REAL.title || "ADS-B capture"}</b><br>${REAL.n_heard || REAL.n_aircraft} heard · ${REAL.n_aircraft} mapped · ${Math.round(REAL.duration_s)} s · ▣ = receiver` });
    const ctrl = el("div", { class: "map-ctrl" });
    const play = el("button", { class: "btn", text: playing ? "⏸" : "▶" });
    const tslide = el("input", { type: "range", min: 0, max: Math.ceil(REAL.duration_s), step: 1, value: cursor });
    const tlabel = el("span", { class: "tlabel", text: fmtT(cursor) });
    play.addEventListener("click", () => { playing ? stopPlay() : startPlay(ctx); play.textContent = playing ? "⏸" : "▶"; });
    tslide.addEventListener("input", () => { cursor = +tslide.value; tlabel.textContent = fmtT(cursor); renderFrame(); });
    ctrl.append(play, tslide, tlabel, speedSelect());
    host.append(badge, ctrl, altLegend(), followButton(), conflictBadge(), timelineStrip());
    grid.append(host);

    map = L.map(host, { zoomControl: true, attributionControl: true, preferCanvas: true }).setView([RX[0], RX[1]], 9);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 13, attribution: "© OpenStreetMap" }).addTo(map);
    // receiver + range rings
    recvMark = L.marker([RX[0], RX[1]], { icon: L.divIcon({ className: "", html: '<div style="color:#4fd1c5;font-size:20px;text-shadow:0 0 6px #000">▣</div>', iconSize: [20, 20], iconAnchor: [10, 10] }) }).addTo(map).bindTooltip("receiver");
    for (const km of [20, 40, 60]) L.circle([RX[0], RX[1]], { radius: km * 1000, color: "#2d4053", weight: 1, fill: false, dashArray: "4 6" }).addTo(map);
    trailLayer = L.layerGroup().addTo(map);
    layer = L.layerGroup().addTo(map);
    // tslide/tlabel refs for the animation
    EXPO.tslide = tslide; EXPO.tlabel = tlabel; EXPO.play = play;
    renderFn = renderFrame;
    setTimeout(() => map && map.invalidateSize(), 60);
    renderFrame();
    if (!playing) { startPlay(ctx); play.textContent = "⏸"; }   // live from the start

    res.append(h("Now showing"));
    res.append(el("div", { class: "metric-grid" }, [
      metric("Aircraft", String(REAL.n_aircraft), { cls: "m-accent", sub: "with positions" }),
      metric("Window", fmtT(cursor), { sub: `/ ${fmtT(REAL.duration_s)}` }),
    ]));
    res.append(expl("What you're seeing",
      "Every dot is a real aircraft decoded from the Dec-14 two-channel capture — single-message CPR positions resolved against the known Chicago receiver, so each DF17 frame places its own aircraft. Press play to sweep the ~5-minute recording. The coherent AoA from the antenna pair points at these same aircraft."));
  },

  async updateSynth(ctx) {
    teardownMap();
    const grid = clear(ctx.els.plotHost); const res = clear(ctx.els.results);
    try { synthData = await ctx.API.traffic({ n, az_lo: azLo, az_hi: azHi, el_hi: elHi, range_km_hi: rngHi, seed }); }
    catch (e) { res.append(note("error: " + e.message, true)); return; }
    const A = synthData.aircraft;
    const d3 = makePlot(grid, "ex-3d", true); d3.classList.add("tall");
    Plotly.react(d3, [{
      type: "scatter3d", mode: "markers", x: A.map((a) => a.E / 1e3), y: A.map((a) => a.N / 1e3), z: A.map((a) => a.U / 1e3),
      marker: { size: A.map((a) => 3 + (a.rssi_db + 90) / 12), color: A.map((a) => a.rssi_db), colorscale: "Viridis",
        colorbar: { title: { text: "RSSI dB", font: { color: "#9fb2c4", size: 10 } }, tickfont: { color: "#6b7f93", size: 9 }, len: 0.6, thickness: 10, x: 0.98 }, opacity: 0.9 },
      text: A.map((a) => `${a.id}  ${a.range_km.toFixed(0)}km  ${a.az.toFixed(0)}°`), hoverinfo: "text",
    }, { type: "scatter3d", mode: "markers", x: [0], y: [0], z: [0], marker: { size: 5, color: COL.a, symbol: "diamond" }, text: ["receiver"], hoverinfo: "text" }],
      { ...scene3dLayout("Aircraft positions (km, ENU · ◆ = receiver)", { xlabel: "East", ylabel: "North", zlabel: "Up" }), showlegend: false }, { displayModeBar: false, responsive: true });
    const sky = makePlot(grid, "ex-sky", false);
    draw(sky, [{ type: "scatterpolar", mode: "markers", theta: A.map((a) => a.az), r: A.map((a) => a.el), marker: { color: A.map((a) => a.rssi_db), colorscale: "Viridis", size: 7 }, text: A.map((a) => a.id), hoverinfo: "text+r+theta" }],
      { ...baseLayout("Sky (az × elevation)"), polar: { bgcolor: "rgba(0,0,0,0)", radialaxis: { range: [0, Math.max(20, elHi)], gridcolor: "#1b2836", tickfont: { color: "#6b7f93", size: 9 } }, angularaxis: { rotation: 90, direction: "clockwise", gridcolor: "#1b2836", tickfont: { color: "#9fb2c4", size: 9 } } } });
    const cf = makePlot(grid, "ex-cfo", false);
    draw(cf, [{ x: A.map((a) => a.cfo_khz), type: "histogram", marker: { color: COL.b }, nbinsx: 20 }],
      baseLayout("Transponder carrier offset", { xaxis: { title: "Δf (kHz)", gridcolor: "#1b2836" }, yaxis: { title: "count", gridcolor: "#1b2836" } }));
    res.append(h("Scene", `${synthData.n} aircraft`));
    res.append(el("div", { class: "metric-grid" }, [metric("Median range", medianR(A).toFixed(0) + " km", { cls: "m-accent" }), metric("Az span", `${azLo}–${azHi}°`, { sub: "traffic box" })]));
    res.append(h("Aircraft (click to select)"));
    A.slice().sort((a, b) => a.range_km - b.range_km).forEach((a) => {
      const idx = A.indexOf(a);
      const row = el("div", { class: "list-item" + (picked === idx ? " sel" : "") }, [el("span", { class: "nm", text: a.id }), el("span", { class: "muted small", text: `${a.az.toFixed(0)}°/${a.el.toFixed(0)}° · ${a.range_km.toFixed(0)}km` })]);
      row.addEventListener("click", () => { picked = idx; this.panel(ctx); });
      res.append(row);
    });
  },
};

// shared animation refs
const EXPO = {};
const PLANES = {};   // icao -> persistent Leaflet marker
let renderFn = null; // per-mode frame renderer driven by the play timer

function altColor(alt) {   // metres -> blue(low) .. red(high)
  const x = Math.max(0, Math.min(1, alt / 12000));
  const r = Math.round(40 + 215 * x), g = Math.round(120 + 60 * (1 - Math.abs(x - 0.5) * 2)), b = Math.round(230 * (1 - x) + 40);
  return `rgb(${r},${g},${b})`;
}
function bearing(a, b) {
  const R = Math.PI / 180;
  const y = Math.sin((b.lon - a.lon) * R) * Math.cos(b.lat * R);
  const x = Math.cos(a.lat * R) * Math.sin(b.lat * R) - Math.sin(a.lat * R) * Math.cos(b.lat * R) * Math.cos((b.lon - a.lon) * R);
  return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
}
function atTime(track, t) {       // interpolated position + heading at time t (null if not active)
  if (!track.length) return null;
  if (t < track[0].t - 1 || t > track[track.length - 1].t + 25) return null;
  let prev = track[0];
  for (const p of track) {
    if (p.t <= t) { prev = p; continue; }
    const f = (t - prev.t) / Math.max(0.1, p.t - prev.t);   // interpolate
    return { lat: prev.lat + f * (p.lat - prev.lat), lon: prev.lon + f * (p.lon - prev.lon),
      alt: prev.alt + f * (p.alt - prev.alt), az: prev.az, el: prev.el, rng: prev.rng, hdg: bearing(prev, p) };
  }
  const p2 = track[track.length - 1], p1 = track[track.length - 2] || p2;
  return (t - prev.t) <= 25 ? { ...prev, hdg: bearing(p1, p2) } : null;   // past last, briefly held
}
function atTimeSurf(track, t) {   // interpolated surface position (ground transmitters)
  if (!track.length) return null;
  if (t < track[0].t - 1 || t > track[track.length - 1].t + 30) return null;
  let prev = track[0];
  for (const p of track) {
    if (p.t <= t) { prev = p; continue; }
    const f = (t - prev.t) / Math.max(0.1, p.t - prev.t);
    return { lat: prev.lat + f * (p.lat - prev.lat), lon: prev.lon + f * (p.lon - prev.lon), spd: prev.spd, hdg: prev.hdg };
  }
  return (t - prev.t) <= 30 ? { ...prev } : null;
}
function planeIcon(color, hdg, sel) {
  const s = sel ? 28 : 21;
  const html = `<div class="plane-rot" style="transform:rotate(${hdg}deg)"><svg viewBox="0 0 24 24" width="${s}" height="${s}">` +
    `<path d="M12 1.6 L13.3 10.4 L22 14.6 L22 16.6 L13.3 14 L12.9 20 L15.6 21.8 L15.6 22.8 L12 21.7 L8.4 22.8 L8.4 21.8 L11.1 20 L10.7 14 L2 16.6 L2 14.6 L10.7 10.4 Z" ` +
    `fill="${color}" stroke="${sel ? "#ffffff" : "rgba(0,0,0,0.55)"}" stroke-width="${sel ? 1.1 : 0.6}"/></svg></div>`;
  return L.divIcon({ className: "plane-mark", html, iconSize: [s, s], iconAnchor: [s / 2, s / 2] });
}
function renderFrame() {
  if (!map || !REAL) return;
  trailLayer.clearLayers();        // trails are cheap canvas lines — rebuild each frame
  if (showTracks) for (const a of REAL.aircraft) { if (!passType(a)) continue; L.polyline(a.track.map((p) => [p.lat, p.lon]), { color: "#7cf2d8", weight: 0.8, opacity: 0.3 }).addTo(trailLayer); }
  computeConflicts();
  if (showConflicts) for (const c of conflicts) L.polyline([[c.A.lat, c.A.lon], [c.B.lat, c.B.lon]], { color: "#ff5a5a", weight: 2, opacity: 0.95, dashArray: "5 4" }).addTo(trailLayer);
  let shown = 0;
  const active = new Set();
  for (const a of REAL.aircraft) {
    if (!passType(a)) continue;
    const pt = atTime(a.track, cursor); if (!pt) continue;
    shown++; active.add(a.icao);
    if (showCones) { const selc = a.icao === selIcao; L.polygon(coneRingLngLat(pt).map((c) => [c[1], c[0]]), { stroke: false, fillColor: selc ? "#ffd166" : "#f2d24b", fillOpacity: selc ? 0.26 : 0.08 }).addTo(trailLayer); }
    const sel = a.icao === selIcao;
    let m = PLANES[a.icao];
    if (!m) {                       // create once, then reuse (smooth motion, no flicker)
      m = L.marker([pt.lat, pt.lon], { icon: planeIcon(altColor(pt.alt), pt.hdg || 0, sel), riseOnHover: true });
      m.bindTooltip(a.callsign || a.icao, { direction: "top", offset: [0, -8], className: "plane-tip" });
      m.bindPopup("", { className: "ac-popup" });
      m.on("click", () => { selIcao = a.icao; follow = true; syncFollowBtn(); renderFrame(); });
      m.addTo(layer); PLANES[a.icao] = m;
    } else {
      m.setLatLng([pt.lat, pt.lon]); m.setIcon(planeIcon(altColor(pt.alt), pt.hdg || 0, sel));
    }
    m.setZIndexOffset(sel ? 1000 : 0);
    m.setPopupContent(`<div class="ac-pop"><b>${a.callsign || a.icao}</b><br>${a.icao}<br>alt ${Math.round(pt.alt / 0.3048).toLocaleString()} ft<br>hdg ${Math.round(pt.hdg || 0)}°<br>az ${pt.az.toFixed(0)}° · el ${pt.el.toFixed(1)}°<br>range ${pt.rng.toFixed(1)} km</div>`);
    const tr = a.track.filter((p) => p.t <= cursor && p.t > cursor - 45).map((p) => [p.lat, p.lon]);
    if (tr.length > 1) L.polyline(tr, { color: sel ? "#ffffff" : altColor(pt.alt), weight: sel ? 2.5 : 1, opacity: sel ? 0.9 : 0.38 }).addTo(trailLayer);
    if (sel) L.polyline([[REAL.receiver.lat, REAL.receiver.lon], [pt.lat, pt.lon]], { color: "#4fd1c5", weight: 1, dashArray: "3 5", opacity: 0.75 }).addTo(trailLayer);
  }
  for (const icao in PLANES) if (!active.has(icao)) { layer.removeLayer(PLANES[icao]); delete PLANES[icao]; }
  // WS4: 12λ ambiguous-bearing fan for the selected aircraft — every azimuth that shares
  // its wrapped inter-channel phase. Blind bearing cannot distinguish them; ADS-B can.
  if (showAmbig && selIcao) {
    const a = REAL.aircraft.find((x) => x.icao === selIcao);
    const pt = a && atTime(a.track, cursor);
    if (pt) {
      const al = aliasSet(pt.az, pt.el);
      for (const az of al.candidates) {
        const isTrue = Math.min(Math.abs(az - al.trueAz), 360 - Math.abs(az - al.trueAz)) < 1.0;
        const end = dest(RX[0], RX[1], az, 48000);
        L.polyline([[RX[0], RX[1]], [end[0], end[1]]],
          { color: isTrue ? "#ffd166" : "#ff7a7a", weight: isTrue ? 2.6 : 1.1, opacity: isTrue ? 0.98 : 0.55 }).addTo(trailLayer);
      }
    }
  }
  // MEASURED beamformer response for the selected aircraft — continuous cyan fan
  // (brightness = delay-and-sum output from the measured IQ phase) + peak markers.
  if (showBeam && selIcao) {
    const a = REAL.aircraft.find((x) => x.icao === selIcao);
    const pt = a && atTime(a.track, cursor);
    const ms = a && measDphiAt(a, cursor);
    if (pt && ms) {
      const resp = beamAz(ms.dp, ms.co, pt.el, 180);
      for (const r of resp) {
        if (r.B < 0.55) continue;
        const t = (r.B - 0.55) / 0.45, end = dest(RX[0], RX[1], r.az, 46000);
        L.polyline([[RX[0], RX[1]], [end[0], end[1]]], { color: beamColor(t), weight: 0.7 + 2.3 * t, opacity: 0.1 + 0.55 * t }).addTo(trailLayer);
      }
      for (const pk of beamPeaks(resp, 0.9)) {
        const end = dest(RX[0], RX[1], pk.az, 46000);
        L.circleMarker([end[0], end[1]], { radius: 3.6, color: "#0a0f16", weight: 0.6, fillColor: "#7cf2ff", fillOpacity: 0.95 }).addTo(trailLayer);
      }
    }
  }
  // surface traffic (taxiing / stationary ground transmitters) — flat squares
  if (showSurface && REAL.surface) for (const s of REAL.surface) {
    if (!passType(s)) continue;
    const pt = atTimeSurf(s.track, cursor); if (!pt) continue;
    const moving = pt.spd > 3, col = moving ? "#5fd38a" : "#8a97a5", ssel = s.icao === selIcao;
    L.rectangle([[pt.lat - 0.0018, pt.lon - 0.0024], [pt.lat + 0.0018, pt.lon + 0.0024]],
      { color: ssel ? "#fff" : col, weight: ssel ? 2 : 1, fillColor: col, fillOpacity: 0.85 })
      .addTo(trailLayer).bindTooltip(`${s.callsign || s.icao} · ${moving ? Math.round(pt.spd) + " kt taxi" : "parked"}${s.airport ? " · " + s.airport : ""}`, { className: "plane-tip" })
      .on("click", () => { selIcao = s.icao; follow = true; syncFollowBtn(); if (map) map.setView([pt.lat, pt.lon], Math.max(map.getZoom(), 12)); renderFrame(); });
  }
  drawTimeline();
  updateBeamLive();
  if (EXPO.tslide) { EXPO.tslide.value = cursor; EXPO.tlabel.textContent = fmtT(cursor) + `  ·  ${shown} up`; }
}
function startPlay(ctx) {
  if (!REAL || playing) return;
  playing = true;
  timer = setInterval(() => {
    cursor += speed * 0.12; if (cursor > REAL.duration_s) cursor = 0;
    (renderFn || renderFrame)();
    followSelected();
  }, 120);
}
function followSelected() {
  if (!follow || !selIcao || !REAL) return;
  const a = REAL.aircraft.find((x) => x.icao === selIcao); if (!a) return;
  const pt = atTime(a.track, cursor); if (!pt) return;
  if (showAmbig || showBeam) {   // keep the receiver + fan framed; only re-fit if the aircraft drifts out of view
    if (map && !map.getBounds().contains([pt.lat, pt.lon])) fitFanView(pt);
    else if (map3d) { const b = map3d.getBounds(); if (!b.contains([pt.lon, pt.lat])) fitFanView(pt); }
    return;
  }
  if (map3d) map3d.easeTo({ center: [pt.lon, pt.lat], bearing: headingUp ? (pt.hdg || map3d.getBearing()) : map3d.getBearing(), duration: 110 });
  else if (map) map.setView([pt.lat, pt.lon], map.getZoom(), { animate: false });
}
function syncFollowBtn() {
  const b = document.querySelector(".map-follow .btn"); if (!b) return;
  b.className = "btn" + (follow ? " on" : ""); b.textContent = follow ? "⦿ Following" : "◎ Follow";
}
function conflictBadge() { const b = el("div", { class: "conf-badge" }); EXPO.confBadge = b; return b; }
function timelineStrip() {
  const cap = el("div", { class: "tl-cap", text: "⚠ close-approach timeline — click to seek" });
  const c = el("canvas", { class: "tl-canvas" });
  const wrap = el("div", { class: "map-timeline" }, [cap, c]);
  EXPO.timeline = c; EXPO.timelineWrap = wrap;
  c.addEventListener("click", (e) => {
    if (!REAL) return; const r = c.getBoundingClientRect();
    cursor = Math.max(0, Math.min(REAL.duration_s, ((e.clientX - r.left) / r.width) * REAL.duration_s));
    (renderFn || renderFrame)(); if (EXPO.tslide) { EXPO.tslide.value = cursor; EXPO.tlabel.textContent = fmtT(cursor); } drawTimeline();
  });
  return wrap;
}
function drawTimeline() {
  const c = EXPO.timeline, wrap = EXPO.timelineWrap; if (!c || !wrap) return;
  if (!showConflicts || !scoreboard) { wrap.style.display = "none"; return; }
  wrap.style.display = "";
  const w = c.clientWidth || 320, h = 26, dpr = Math.min(devicePixelRatio, 2);
  if (c.width !== w * dpr) { c.width = w * dpr; c.height = h * dpr; }
  const g = c.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
  const dur = REAL.duration_s || 1, mc = scoreboard.maxCount || 1;
  g.fillStyle = "rgba(255,255,255,.05)"; g.fillRect(0, h - 2, w, 1.5);
  for (const e of scoreboard.timeline) {
    if (!e.count) continue;
    const x = (e.t / dur) * w, bh = 3 + (e.count / mc) * (h - 5), warm = e.count / mc;
    g.fillStyle = `rgba(240,${Math.round(150 - warm * 110)},${Math.round(70 - warm * 40)},.92)`;
    g.fillRect(x - 1, h - 2 - bh, 2, bh);
  }
  if (scoreboard.closest) { const x = (scoreboard.closest.t / dur) * w; g.fillStyle = "#ff5a5a"; g.beginPath(); g.moveTo(x, 0); g.lineTo(x - 3.5, 6); g.lineTo(x + 3.5, 6); g.closePath(); g.fill(); }
  const cx = (cursor / dur) * w; g.strokeStyle = "#7cf2d8"; g.lineWidth = 1.5; g.beginPath(); g.moveTo(cx, 0); g.lineTo(cx, h); g.stroke();
}
function speedSelect() {
  const s = el("select", { class: "speed-sel", title: "playback speed (1× = real time)" },
    [1, 5, 15, 60].map((v) => el("option", { value: v, ...(v === speed ? { selected: "" } : {}) }, [v + "×"])));
  s.addEventListener("change", () => { speed = +s.value; });
  return s;
}
function followButton() {
  const b = el("button", { class: "btn" + (follow ? " on" : ""), text: follow ? "⦿ Following" : "◎ Follow" });
  b.addEventListener("click", () => {
    follow = !follow; syncFollowBtn();
    if (follow && selIcao) { const a = REAL.aircraft.find((x) => x.icao === selIcao); if (a) focusAircraft(a); }
  });
  return el("div", { class: "map-follow" }, [b]);
}
function stopPlay() { playing = false; if (timer) { clearInterval(timer); timer = null; } }
// WS4: frame the receiver (fan origin, fixed) + the aircraft, so the whole 12λ alias
// fan is visible. Boxed around the receiver, sized to include the aircraft.
function fitFanView(pt) {
  const r = Math.max(Math.abs(pt.lat - RX[0]), Math.abs(pt.lon - RX[1])) * 1.25 + 0.015;
  if (map) map.fitBounds([[RX[0] - r, RX[1] - r], [RX[0] + r, RX[1] + r]], { animate: true, maxZoom: 12, padding: [20, 20] });
  else if (map3d) { const b = new maplibregl.LngLatBounds([RX[1] - r, RX[0] - r], [RX[1] + r, RX[0] + r]); map3d.fitBounds(b, { padding: 40, maxZoom: 13, duration: 900 }); map3d.triggerRepaint(); }
}
function focusAircraft(a) {
  const pt = atTime(a.track, cursor) || a.track[a.track.length - 1]; if (!pt) return;
  if (showAmbig || showBeam) { fitFanView(pt); if (map) renderFrame(); return; }   // keep receiver + fan in view
  if (map3d) { map3d.flyTo({ center: [pt.lon, pt.lat], zoom: 14, pitch: 62, bearing: map3d.getBearing(), duration: 1600 }); map3d.triggerRepaint(); }
  else if (map) { map.panTo([pt.lat, pt.lon]); renderFrame(); }
}
function teardownMap() {
  stopPlay(); renderFn = null;
  for (const k in PLANES) delete PLANES[k];
  if (map) { try { map.remove(); } catch (e) {} map = null; layer = null; trailLayer = null; recvMark = null; }
  if (map3d) { try { map3d.remove(); } catch (e) {} map3d = null; ac3dLayer = null; }
  if (EXPO.fpRO) { try { EXPO.fpRO.disconnect(); } catch (e) {} EXPO.fpRO = null; }
  if (EXPO.fpFS) { document.removeEventListener("fullscreenchange", EXPO.fpFS); EXPO.fpFS = null; }
  if (document.fullscreenElement) { try { document.exitFullscreen(); } catch (e) {} }
  window.removeEventListener("mousemove", onFpMove);
  fpCanvas = null; fpCtx2 = null; fpDrag = null; fpHits = [];
  EXPO.tslide = null; EXPO.beamLive = null;
}

// ---- 3D map: satellite basemap + extruded OSM buildings ------------------- //
const STYLE_3D = {
  version: 8,
  sources: {
    sat: { type: "raster", tileSize: 256, maxzoom: 19, attribution: "Imagery © Esri",
      tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"] },
    omt: { type: "vector", url: "https://tiles.openfreemap.org/planet" },
  },
  layers: [
    { id: "sat", type: "raster", source: "sat" },
    { id: "buildings", type: "fill-extrusion", source: "omt", "source-layer": "building", minzoom: 12,
      paint: {
        "fill-extrusion-color": ["interpolate", ["linear"], ["coalesce", ["get", "render_height"], ["get", "height"], 8],
          0, "#c7cbd2", 60, "#d6dade", 160, "#e6e9ec", 350, "#f2f4f6"],
        "fill-extrusion-height": ["interpolate", ["linear"], ["zoom"], 12, 0, 12.6, ["coalesce", ["get", "render_height"], ["get", "height"], 8]],
        "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], ["get", "min_height"], 0],
        "fill-extrusion-opacity": 0.82, "fill-extrusion-vertical-gradient": true,
      } },
  ],
};

// altitude shown compressed (like flight trackers) so planes float above the
// skyline instead of being kilometres up at city scale.
function displayAlt(alt_m) { return 260 + Math.max(0, alt_m) * 0.11; }

// a low-poly airliner: fuselage + nose/tail cones + swept wings + tail fins,
// nose along +X, flat in the X-Y (ground) plane, up = +Z.
let _planeTpl = null;
function planeTemplate() {
  if (_planeTpl) return _planeTpl;
  const g = new THREE.Group();
  const body = new THREE.MeshStandardMaterial({ color: 0xeef2f6, metalness: 0.45, roughness: 0.38, emissive: 0x223044, emissiveIntensity: 0.12 });
  const fus = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, 1.5, 14), body); fus.rotation.z = Math.PI / 2; g.add(fus);
  const nose = new THREE.Mesh(new THREE.ConeGeometry(0.1, 0.4, 14), body); nose.rotation.z = -Math.PI / 2; nose.position.x = 0.95; g.add(nose);
  const tail = new THREE.Mesh(new THREE.ConeGeometry(0.1, 0.34, 14), body); tail.rotation.z = Math.PI / 2; tail.position.x = -0.84; g.add(tail);
  const wing = new THREE.Mesh(new THREE.BoxGeometry(0.44, 2.0, 0.04), body); wing.position.x = -0.02; g.add(wing);
  const hstab = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.86, 0.03), body); hstab.position.x = -0.78; g.add(hstab);
  const vstab = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.03, 0.36), body); vstab.position.set(-0.78, 0, 0.18); g.add(vstab);
  for (const dx of [-0.02]) for (const dy of [0.55, -0.55]) {   // under-wing engines
    const eng = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.26, 10), body);
    eng.rotation.z = Math.PI / 2; eng.position.set(dx + 0.06, dy, -0.07); g.add(eng);
  }
  _planeTpl = g; return g;
}
function newPlane() {
  const g = planeTemplate().clone(true);
  g.traverse((o) => { if (o.isMesh) o.material = o.material.clone(); });
  return g;
}

function aircraftLayer() {
  const SIZE = 420;   // exaggerated wingspan (m) so planes read at city scale
  return {
    id: "aircraft-3d", type: "custom", renderingMode: "3d",
    onAdd(m, gl) {
      this.scene = new THREE.Scene();
      this.camera = new THREE.Camera();
      this.scene.add(new THREE.AmbientLight(0xffffff, 0.8));
      const dl = new THREE.DirectionalLight(0xffffff, 0.9); dl.position.set(0.4, -0.7, 1.0); this.scene.add(dl);
      const dl2 = new THREE.DirectionalLight(0x90b0d0, 0.4); dl2.position.set(-0.5, 0.6, 0.4); this.scene.add(dl2);
      this.planes = {};
      this.renderer = new THREE.WebGLRenderer({ canvas: m.getCanvas(), context: gl, antialias: true });
      this.renderer.autoClear = false;
    },
    render(gl, matrix) {
      const active = new Set(); let shown = 0;
      for (const a of REAL.aircraft) {
        if (!passType(a)) continue;
        const pt = atTime(a.track, cursor); if (!pt) continue;
        shown++; active.add(a.icao);
        const sel = a.icao === selIcao;
        const merc = maplibregl.MercatorCoordinate.fromLngLat([pt.lon, pt.lat], displayAlt(pt.alt));
        const s = merc.meterInMercatorCoordinateUnits() * SIZE * (sel ? 1.6 : 1);
        let p = this.planes[a.icao];
        if (!p) { p = newPlane(); this.scene.add(p); this.planes[a.icao] = p; }
        const ac = altColor(pt.alt);
        p.traverse((o) => { if (o.isMesh) { o.material.color.set(sel ? "#ffffff" : ac); o.material.emissive.set(sel ? "#ffd166" : ac); o.material.emissiveIntensity = sel ? 0.55 : 0.28; } });
        p.position.set(merc.x, merc.y, merc.z);
        p.scale.set(s, s, s);
        p.rotation.set(0, 0, Math.atan2(-Math.cos(pt.hdg * Math.PI / 180), Math.sin(pt.hdg * Math.PI / 180)));
        p.visible = true;
      }
      for (const icao in this.planes) if (!active.has(icao)) this.planes[icao].visible = false;
      this.camera.projectionMatrix = new THREE.Matrix4().fromArray(matrix);
      this.renderer.resetState();
      this.renderer.render(this.scene, this.camera);
      if (EXPO.tslide) { EXPO.tslide.value = cursor; EXPO.tlabel.textContent = fmtT(cursor) + `  ·  ${shown} up`; }
    },
  };
}
function altLegend() {
  const stops = [0, 2500, 5000, 7500, 10000, 12000].map((a) => altColor(a));
  const bar = el("div", { class: "ll-bar", style: `background:linear-gradient(to top, ${stops.join(",")})` });
  const ticks = el("div", { class: "ll-ticks" }, [
    el("span", {}, ["39k"]), el("span", {}, ["26k"]), el("span", {}, ["13k"]), el("span", {}, ["0 ft"])]);
  return el("div", { class: "map-legend" }, [ticks, bar, el("div", { class: "ll-cap" }, ["altitude"])]);
}
// ---- recordings, overlays, per-aircraft metrics -------------------------- //
async function ensureData(ctx, lab) {
  if (!recordings) {
    try { recordings = (await ctx.API.recordings()).recordings || []; } catch (e) { recordings = []; }
    // static-mode fallback: both real recordings ship as data/*.json, so the
    // Explorer runs with no engine (a shared static build can still switch recordings).
    if (!recordings.length) recordings = [
      { file: "dec14.json", title: "Dec-14 · Chicago", n_aircraft: 58 },
      { file: "dec8.json",  title: "Dec-8 · Chicago",  n_aircraft: 128 },
    ];
    if (recordings.length && !recordings.find((r) => r.file === curRecFile)) curRecFile = recordings[0].file;
  }
  if (!REAL || REAL.__file !== curRecFile) {
    try { const d = await (await fetch("data/" + curRecFile)).json(); d.__file = curRecFile; REAL = d; }
    catch (e) { return false; }
    try { BEAM = await (await fetch("data/beam_" + curRecFile)).json(); } catch (e) { BEAM = null; }   // measured IQ combining gain + validation
    try { PINGS = await (await fetch("data/pings_" + curRecFile)).json(); } catch (e) { PINGS = null; }  // real elicited-reply (radar illumination) times
    if (!MOUNTED) return false;   // a lab switch happened while we were fetching — abort so we don't re-inject explorer over the new lab
    RX[0] = REAL.receiver.lat; RX[1] = REAL.receiver.lon; cursor = 0; selIcao = null; follow = false; scoreboard = null;
    typeFilter = new Set(REAL.aircraft.map((a) => a.type || "Unknown"));   // all enabled
    if (REAL.selfcal) baselineAzDeg = Math.round(REAL.selfcal.baseline_az_deg % 180);  // real fitted array orientation
    tracksDirty = true;
    if (showConflicts) computeScoreboard();
    if (lab) lab.panel(ctx);
  }
  return true;
}
function loadRecording(ctx, lab) { stopPlay(); REAL = null; lab.update(ctx); }
function refreshOverlays() { tracksDirty = true; if (map) renderFrame(); if (map3d) { update3dOverlays(); drawTimeline(); map3d.triggerRepaint(); } }

function dest(lat, lon, brg, d) {    // destination lat/lon from a bearing+distance
  const R = 6371000, br = brg * Math.PI / 180, la = lat * Math.PI / 180, lo = lon * Math.PI / 180, dr = d / R;
  const la2 = Math.asin(Math.sin(la) * Math.cos(dr) + Math.cos(la) * Math.sin(dr) * Math.cos(br));
  const lo2 = lo + Math.atan2(Math.sin(br) * Math.sin(dr) * Math.cos(la), Math.cos(dr) - Math.sin(la) * Math.sin(la2));
  return [la2 * 180 / Math.PI, ((lo2 * 180 / Math.PI) + 540) % 360 - 180];
}
const CONE_HALF = 2.4;  // deg; the array's ~4.8° grating-limited resolution at 12 λ
function gcBearing(la1, lo1, la2, lo2) {   // great-circle initial bearing
  const r = Math.PI / 180;
  const y = Math.sin((lo2 - lo1) * r) * Math.cos(la2 * r);
  const x = Math.cos(la1 * r) * Math.sin(la2 * r) - Math.sin(la1 * r) * Math.cos(la2 * r) * Math.cos((lo2 - lo1) * r);
  return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
}
function coneRingLngLat(pt) {   // wedge from the receiver that lands exactly on the aircraft
  const brg = gcBearing(RX[0], RX[1], pt.lat, pt.lon);
  const D = haversine(RX[0], RX[1], pt.lat, pt.lon);
  const ring = [[RX[1], RX[0]]];
  for (let d = -CONE_HALF; d <= CONE_HALF + 0.01; d += CONE_HALF) { const p = dest(RX[0], RX[1], brg + d, D); ring.push([p[1], p[0]]); }
  ring.push([RX[1], RX[0]]); return ring;
}
function haversine(la1, lo1, la2, lo2) {
  const R = 6371000, r = Math.PI / 180, dla = (la2 - la1) * r, dlo = (lo2 - lo1) * r;
  const x = Math.sin(dla / 2) ** 2 + Math.cos(la1 * r) * Math.cos(la2 * r) * Math.sin(dlo / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(x));
}
function _bracket(a, t) { const tr = a.track; let i = 0; for (; i < tr.length - 1; i++) if (tr[i + 1].t > t) break; return [tr[Math.max(0, i)], tr[Math.min(tr.length - 1, i + 1)]]; }
function trackSpeed(a, t) { if (a.track.length < 2) return null; const [p1, p2] = _bracket(a, t); const dt = Math.abs(p2.t - p1.t); if (dt < 0.5) return null; return haversine(p1.lat, p1.lon, p2.lat, p2.lon) / dt * 1.94384; }
function trackClimb(a, t) { if (a.track.length < 2) return null; const [p1, p2] = _bracket(a, t); const dt = Math.abs(p2.t - p1.t); if (dt < 0.5) return null; return (p2.alt - p1.alt) / 0.3048 / (dt / 60); }

function computeConflicts() {
  conflicts = [];
  if (showConflicts && REAL) {
    const act = [];
    for (const a of REAL.aircraft) { if (!passType(a)) continue; const pt = atTime(a.track, cursor); if (pt) act.push({ a, pt }); }
    for (let i = 0; i < act.length; i++) for (let j = i + 1; j < act.length; j++) {
      const A = act[i], B = act[j];
      const hNM = haversine(A.pt.lat, A.pt.lon, B.pt.lat, B.pt.lon) / 1852;
      if (hNM > confHorizNM) continue;
      const vFt = Math.abs(A.pt.alt - B.pt.alt) / 0.3048;
      if (vFt > confVertFt) continue;
      conflicts.push({ aIcao: A.a.icao, bIcao: B.a.icao, a: A.a.callsign || A.a.icao, b: B.a.callsign || B.a.icao, hNM, vFt, A: A.pt, B: B.pt });
    }
    conflicts.sort((x, y) => x.hNM - y.hNM);
  }
  if (EXPO.confBadge) {
    EXPO.confBadge.textContent = !showConflicts ? "" : conflicts.length ? `⚠ ${conflicts.length} close` : "✓ no conflicts";
    EXPO.confBadge.className = "conf-badge" + (conflicts.length ? " hot" : "");
  }
  renderConfList();
}
function computeScoreboard() {
  scoreboard = null;
  if (!REAL) return;
  const step = Math.max(2, Math.round(REAL.duration_s / 320));   // samples over the replay
  const pairs = new Map(); const timeline = []; let maxCount = 1;
  for (let t = 0; t <= REAL.duration_s; t += step) {
    const act = [];
    for (const a of REAL.aircraft) { if (!passType(a)) continue; const pt = atTime(a.track, t); if (pt) act.push({ a, pt }); }
    let cnt = 0;
    for (let i = 0; i < act.length; i++) for (let j = i + 1; j < act.length; j++) {
      const A = act[i], B = act[j];
      const hNM = haversine(A.pt.lat, A.pt.lon, B.pt.lat, B.pt.lon) / 1852;
      if (hNM > confHorizNM) continue;
      const vFt = Math.abs(A.pt.alt - B.pt.alt) / 0.3048;
      if (vFt > confVertFt) continue;
      cnt++;
      const key = [A.a.icao, B.a.icao].sort().join("|");
      const cur = pairs.get(key);
      if (!cur || hNM < cur.hNM) pairs.set(key, { hNM, vFt, t, a: A.a.callsign || A.a.icao, b: B.a.callsign || B.a.icao });
    }
    timeline.push({ t, count: cnt }); if (cnt > maxCount) maxCount = cnt;
  }
  const arr = [...pairs.values()].sort((x, y) => x.hNM - y.hNM);
  scoreboard = { total: arr.length, closest: arr[0] || null, step, timeline, maxCount };
  drawTimeline();
}
function renderConfList() {
  if (!EXPO.confList) return;
  if (EXPO.confHdr) EXPO.confHdr.innerHTML = `Close now <span class="muted">${conflicts.length}</span>`;
  clear(EXPO.confList);
  if (!conflicts.length) { EXPO.confList.append(el("div", { class: "note", text: "no pairs within the thresholds right now." })); return; }
  for (const c of conflicts.slice(0, 10)) {
    const row = el("div", { class: "list-item", style: "border-color:#6a3030;background:linear-gradient(90deg,rgba(239,111,111,.12),transparent)" }, [
      el("span", { class: "nm", text: `${c.a} ⇄ ${c.b}` }),
      el("span", { class: "muted small", text: `${c.hNM.toFixed(1)} NM · ${Math.round(c.vFt)} ft` }),
    ]);
    row.addEventListener("click", () => { selIcao = c.aIcao; follow = true; syncFollowBtn(); const ac = REAL.aircraft.find((x) => x.icao === c.aIcao); if (ac) focusAircraft(ac); if (panelCtx) explorerLab.panel(panelCtx); refreshOverlays(); });
    EXPO.confList.append(row);
  }
}
function update3dOverlays() {
  if (!map3d) return;
  computeConflicts();
  // dynamic layers — rebuilt every frame
  const cones = { type: "FeatureCollection", features: [] };
  const confs = { type: "FeatureCollection", features: [] };
  const surf = { type: "FeatureCollection", features: [] };
  if (showCones) for (const a of REAL.aircraft) { if (!passType(a)) continue; const pt = atTime(a.track, cursor); if (pt) cones.features.push({ type: "Feature", properties: { sel: a.icao === selIcao ? 1 : 0 }, geometry: { type: "Polygon", coordinates: [coneRingLngLat(pt)] } }); }
  if (showConflicts) for (const c of conflicts) confs.features.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: [[c.A.lon, c.A.lat], [c.B.lon, c.B.lat]] } });
  if (showSurface && REAL.surface) for (const s of REAL.surface) { if (!passType(s)) continue; const pt = atTimeSurf(s.track, cursor); if (pt) surf.features.push({ type: "Feature", properties: { moving: pt.spd > 3 }, geometry: { type: "Point", coordinates: [pt.lon, pt.lat] } }); }
  const aliases = { type: "FeatureCollection", features: [] };
  if (showAmbig && selIcao) {
    const a = REAL.aircraft.find((x) => x.icao === selIcao);
    const pt = a && atTime(a.track, cursor);
    if (pt) { const al = aliasSet(pt.az, pt.el);
      for (const az of al.candidates) {
        const isTrue = Math.min(Math.abs(az - al.trueAz), 360 - Math.abs(az - al.trueAz)) < 1.0;
        const end = dest(RX[0], RX[1], az, 48000);
        aliases.features.push({ type: "Feature", properties: { istrue: isTrue }, geometry: { type: "LineString", coordinates: [[RX[1], RX[0]], [end[1], end[0]]] } });
      }
    }
  }
  const beam = { type: "FeatureCollection", features: [] };
  if (showBeam && selIcao) {
    const a = REAL.aircraft.find((x) => x.icao === selIcao);
    const pt = a && atTime(a.track, cursor);
    const ms = a && measDphiAt(a, cursor);
    if (pt && ms) {
      const resp = beamAz(ms.dp, ms.co, pt.el, 180);
      for (const pk of beamPeaks(resp, 0.85)) {
        const end = dest(RX[0], RX[1], pk.az, 46000);
        beam.features.push({ type: "Feature", properties: { b: pk.B }, geometry: { type: "LineString", coordinates: [[RX[1], RX[0]], [end[1], end[0]]] } });
      }
    }
  }
  const cs = map3d.getSource("ac-cones"), xs = map3d.getSource("ac-conflicts"), ss = map3d.getSource("ac-surface"), als = map3d.getSource("ac-aliases"), bs = map3d.getSource("ac-beam");
  if (cs) cs.setData(cones); if (xs) xs.setData(confs); if (ss) ss.setData(surf); if (als) als.setData(aliases); if (bs) bs.setData(beam);
  // static tracks — only rebuilt when they actually change
  if (tracksDirty) {
    const tracks = { type: "FeatureCollection", features: [] };
    if (showTracks) for (const a of REAL.aircraft) { if (!passType(a)) continue; tracks.features.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: a.track.map((p) => [p.lon, p.lat]) } }); }
    const ts = map3d.getSource("ac-tracks"); if (ts) ts.setData(tracks);
    tracksDirty = false;
  }
}
function add3dOverlaySources(m) {
  const empty = { type: "FeatureCollection", features: [] };
  m.addSource("ac-tracks", { type: "geojson", data: empty });
  m.addLayer({ id: "ac-tracks", type: "line", source: "ac-tracks", paint: { "line-color": "#7cf2d8", "line-width": 1, "line-opacity": 0.35 } });
  m.addSource("ac-cones", { type: "geojson", data: empty });
  m.addLayer({ id: "ac-cones", type: "fill", source: "ac-cones", paint: { "fill-color": ["case", ["==", ["get", "sel"], 1], "#ffd166", "#f2d24b"], "fill-opacity": ["case", ["==", ["get", "sel"], 1], 0.42, 0.16], "fill-outline-color": "#ffe08a" } });
  m.addSource("ac-conflicts", { type: "geojson", data: empty });
  m.addLayer({ id: "ac-conflicts", type: "line", source: "ac-conflicts", paint: { "line-color": "#ff5a5a", "line-width": 2.5, "line-opacity": 0.95, "line-dasharray": [2, 1] } });
  m.addSource("ac-surface", { type: "geojson", data: empty });
  m.addLayer({ id: "ac-surface", type: "circle", source: "ac-surface", paint: {
    "circle-radius": 4, "circle-color": ["case", ["get", "moving"], "#5fd38a", "#8a97a5"],
    "circle-stroke-color": "#0a0f16", "circle-stroke-width": 1, "circle-opacity": 0.95 } });
  m.addSource("ac-aliases", { type: "geojson", data: empty });
  m.addLayer({ id: "ac-aliases", type: "line", source: "ac-aliases", paint: {
    "line-color": ["case", ["get", "istrue"], "#ffd166", "#ff6b6b"],
    "line-width": ["case", ["get", "istrue"], 2.6, 0.9],
    "line-opacity": ["case", ["get", "istrue"], 0.95, 0.4] } });
  m.addSource("ac-beam", { type: "geojson", data: empty });
  m.addLayer({ id: "ac-beam", type: "line", source: "ac-beam", paint: {
    "line-color": "#7cf2ff", "line-width": ["+", 1.0, ["*", 2.4, ["coalesce", ["get", "b"], 0.5]]], "line-opacity": 0.9 } });
}

// ---- Lab View: first-person from the receiver ----------------------------- //
async function ensureEnv() {
  if (fpEnv) return;
  try {
    const d = await (await fetch("data/environments/chicago_near_rx.geojson")).json();
    const RXll = d.receiver || { lat: RX[0], lon: RX[1] };
    const coslat = Math.cos(RXll.lat * Math.PI / 180), B = [];
    for (const f of d.features || []) {
      const g = f.geometry; if (!g) continue;
      const ring = g.type === "Polygon" ? g.coordinates[0] : (g.coordinates[0] && g.coordinates[0][0]);
      if (!ring || !ring.length) continue;
      let la = 0, lo = 0; for (const p of ring) { lo += p[0]; la += p[1]; } la /= ring.length; lo /= ring.length;
      const e = (lo - RXll.lon) * 111320 * coslat, n = (la - RXll.lat) * 110540, dist = Math.hypot(e, n);
      if (dist < 3) continue;
      const az = (Math.atan2(e, n) * 180 / Math.PI + 360) % 360;
      let hw = 0; for (const p of ring) { const pe = (p[0] - RXll.lon) * 111320 * coslat, pn = (p[1] - RXll.lat) * 110540; const d2 = Math.abs(wrapDeg((Math.atan2(pe, pn) * 180 / Math.PI + 360) % 360 - az)); if (d2 > hw) hw = d2; }
      const H = (f.properties && f.properties.h) || 10;
      let seed = Math.round(dist * 13 + az * 7) >>> 0; const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
      const wins = [];
      if (H > 40) { const nw = 4 + Math.floor(rnd() * 10); for (let k = 0; k < nw; k++) wins.push({ daz: (rnd() * 2 - 1) * hw * 0.85, frac: 0.25 + rnd() * 0.68 }); }
      B.push({ az, dist, h: H, hw: Math.min(hw, 25), wins });
    }
    fpEnv = B;
  } catch (e) { fpEnv = []; }
}
async function ensureFpImg() {
  if (fpImg) return;
  await new Promise((res) => { const im = new Image(); im.onload = () => { fpImg = im; res(); }; im.onerror = () => res(); im.src = "data/labview_ar.jpg"; });
}
function buildSky() {
  const N = 720, sky = new Float32Array(N).fill(-90);
  for (const b of (fpEnv || [])) {
    const elTop = Math.atan2(b.h - fpAnt, b.dist) * 180 / Math.PI;
    for (let a = b.az - b.hw; a <= b.az + b.hw; a += 0.5) { const i = ((Math.round(a * 2) % N) + N) % N; if (elTop > sky[i]) sky[i] = elTop; }
  }
  fpSky = sky; fpSkyAnt = fpAnt;
}
function skyEl(az) { if (!fpSky) return -90; return fpSky[((Math.round(az * 2) % 720) + 720) % 720]; }
function fpProject(az, el) {
  const cv = fpCanvas; if (!cv) return null;
  const w = cv.width, h = cv.height, dAz = wrapDeg(az - fpAz) * Math.PI / 180;
  if (Math.abs(dAz) > 1.45) return null;
  const fovH = fpFov * Math.PI / 180, fovV = 2 * Math.atan(Math.tan(fovH / 2) * h / w), dEl = (el - fpEl) * Math.PI / 180;
  return { x: w / 2 + (Math.tan(dAz) / Math.tan(fovH / 2)) * (w / 2), y: h / 2 - (Math.tan(dEl) / Math.tan(fovV / 2)) * (h / 2) };
}
function fpResize() { const cv = fpCanvas; if (!cv) return; const r = cv.getBoundingClientRect(); cv.width = Math.max(320, Math.round(r.width)); cv.height = Math.max(240, Math.round(r.height)); }
function onFpMove(e) {
  if (!fpDrag || !fpCanvas) return;
  fpDrag.moved += Math.abs(e.movementX || 0) + Math.abs(e.movementY || 0);
  fpAz = ((fpDrag.az - (e.clientX - fpDrag.x) * (fpFov / fpCanvas.getBoundingClientRect().width)) % 360 + 360) % 360;
  fpEl = Math.max(-8, Math.min(60, fpDrag.el + (e.clientY - fpDrag.y) * (fpFov / fpCanvas.getBoundingClientRect().width)));
  fpRender();
}
function onFpClick(e) {
  if (fpDrag && fpDrag.moved > 4) return;
  const r = fpCanvas.getBoundingClientRect(), sx = fpCanvas.width / r.width;
  const x = (e.clientX - r.left) * sx, y = (e.clientY - r.top) * (fpCanvas.height / r.height);
  let best = null, bd = 30 * sx;
  for (const hh of fpHits) { const d = Math.hypot(hh.x - x, hh.y - y); if (d < bd) { bd = d; best = hh.icao; } }
  if (best) { selIcao = best; if (panelCtx) explorerLab.panel(panelCtx); fpRender(); }
}
const _cosd = (d) => Math.cos(d * Math.PI / 180), _acosd = (r) => Math.acos(Math.max(-1, Math.min(1, r))) * 180 / Math.PI;
function initStars(w, h) {
  let s = 20250101 >>> 0; const r = () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
  fpStars = []; for (let i = 0; i < 220; i++) fpStars.push({ x: r(), y: r() * 0.62, rad: 0.4 + r() * 1.3, ph: r() * 6.28 });
}
// Smooth glowing beamformer field across the sky (screen-space, upsampled, additive).
// `contribs` = array of {dphi, coh}; the field is the max over contributors (one
// aircraft, or all active aircraft blended = the whole-sky measured response).
function drawBeamField(g, w, h, contribs, sc) {
  if (!contribs.length) return;
  const DS = 5, fw = Math.max(2, Math.ceil(w / DS)), fh = Math.max(2, Math.ceil(h / DS));
  if (!fpFieldCv) fpFieldCv = document.createElement("canvas");
  if (fpFieldCv.width !== fw || fpFieldCv.height !== fh) { fpFieldCv.width = fw; fpFieldCv.height = fh; }
  const fg = fpFieldCv.getContext("2d"), img = fg.createImageData(fw, fh), D = img.data;
  const fovH = fpFov * Math.PI / 180;
  const thF = Math.tan(fovH / 2), tvF = Math.tan((2 * Math.atan(Math.tan(fovH / 2) * h / w)) / 2);
  const psi = sc.baseline_az_deg, off = sc.offset_deg, K = 360 * sc.D_lam, DEG = Math.PI / 180;
  // crisp ridges (cube) + lower alpha so overlapping responses stay legible, not a blue wash
  const thr = 0.6, aMax = contribs.length > 1 ? 150 : 185;
  for (let j = 0; j < fh; j++) {
    const el = fpEl + Math.atan(-((j * DS / h) * 2 - 1) * tvF) / DEG;
    const ce = Math.cos(el * DEG);
    for (let i = 0; i < fw; i++) {
      const az = fpAz + Math.atan(((i * DS / w) * 2 - 1) * thF) / DEG;
      if (el < skyEl(az)) continue;
      const phi = (K * ce * Math.cos((az - psi) * DEG) + off) * DEG;
      let B = 0;
      for (let k = 0; k < contribs.length; k++) { const b = 0.5 * (1 + contribs[k].coh * Math.cos(phi - contribs[k].dphi * DEG)); if (b > B) B = b; }
      let t = (B - thr) / (1 - thr);
      if (t <= 0.04) continue; t = t * t * t;
      const idx = (j * fw + i) * 4;
      D[idx] = 55 * t + 12; D[idx + 1] = 215 * t + 10; D[idx + 2] = 255 * t; D[idx + 3] = Math.min(220, t * aMax);
    }
  }
  fg.putImageData(img, 0, 0);
  g.save(); g.globalCompositeOperation = "lighter"; g.imageSmoothingEnabled = true; g.drawImage(fpFieldCv, 0, 0, w, h); g.restore();
}
// iso-phase measured ridges (all 12λ alias branches) for one measured phase, in `color`
function drawRidges(g, dphi, sc, color, lw) {
  const psi = sc.baseline_az_deg, off = sc.offset_deg, K = 360 * sc.D_lam;
  for (let m = -14; m <= 14; m++) {
    let pts = [];
    for (let dx = -fpFov * 0.72; dx <= fpFov * 0.72; dx += 0.5) {
      const az = fpAz + dx, ca = _cosd(az - psi); if (Math.abs(ca) < 1e-3) continue;
      const ratio = (dphi + 360 * m - off) / (K * ca); if (ratio < 0 || ratio > 1) continue;
      const el = _acosd(ratio); if (el < skyEl(az)) continue;
      const p = fpProject(az, el); if (p) pts.push(p);
    }
    if (pts.length < 2) continue;
    g.strokeStyle = color; g.lineWidth = lw; g.beginPath(); pts.forEach((p, i) => i ? g.lineTo(p.x, p.y) : g.moveTo(p.x, p.y)); g.stroke();
  }
}
// seconds since this aircraft's most recent elicited reply (radar illumination), or null
function pingAge(icao, t) {
  if (!PINGS || !PINGS.pings) return null;
  const arr = PINGS.pings[icao]; if (!arr || !arr.length) return null;
  let lo = 0, hi = arr.length - 1, best = -1;
  while (lo <= hi) { const mid = (lo + hi) >> 1; if (arr[mid] <= t) { best = mid; lo = mid + 1; } else hi = mid - 1; }
  if (best < 0) return null; const age = t - arr[best];
  return age >= 0 && age < 0.8 ? age : null;
}
function drawFpLegend(g, w, h) {
  const rows = [["dot", "#5aa9ff", "aircraft — reported ADS-B position"],
                ["field", "#7cf2ff", "measured RF beamformer response"],
                ["dash", "#ffd166", "geometric bearing (ADS-B)"]];
  if (fpPings) rows.push(["ring", "#7cf2ff", "radar illumination (real reply)"]);
  const bw = 300, rh = 21, bh = 11 + rows.length * rh, x = 10, y = h - 46 - bh;
  g.fillStyle = "rgba(6,12,22,0.68)"; g.fillRect(x, y, bw, bh);
  g.fillStyle = "rgba(124,242,255,0.5)"; g.fillRect(x, y, 3, bh);
  g.font = "14px DejaVu Sans, sans-serif"; g.textAlign = "left";
  rows.forEach((r, i) => {
    const cy = y + 17 + i * rh, sx = x + 18;
    if (r[0] === "dot") { g.fillStyle = r[1]; g.beginPath(); g.arc(sx, cy - 3, 4, 0, 7); g.fill(); }
    else if (r[0] === "field") { for (let k = 0; k < 3; k++) { g.globalAlpha = 0.3 + k * 0.3; g.fillStyle = r[1]; g.fillRect(sx - 6 + k * 4, cy - 8, 3, 9); } g.globalAlpha = 1; }
    else if (r[0] === "dash") { g.strokeStyle = r[1]; g.lineWidth = 2; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(sx - 7, cy - 3); g.lineTo(sx + 7, cy - 3); g.stroke(); g.setLineDash([]); }
    else if (r[0] === "ring") { g.strokeStyle = r[1]; g.lineWidth = 1.5; g.beginPath(); g.arc(sx, cy - 3, 5, 0, 7); g.stroke(); }
    g.fillStyle = "#e3ebf3"; g.fillText(r[2], x + 36, cy);
  });
}
function fpRender() {
  const g = fpCtx2, cv = fpCanvas; if (!g || !cv || !REAL) return;
  if (!fpSky || fpSkyAnt !== fpAnt) buildSky();
  const w = cv.width, h = cv.height; fpPhase += 0.08;
  if (!fpStars) initStars(w, h);
  g.clearRect(0, 0, w, h);
  const horizonY = (fpProject(fpAz, 0) || { y: h * 0.62 }).y;
  // ---- sky / background ----
  if (fpAR && fpImg && fpImg.complete) {
    const ir = fpImg.width / fpImg.height, cr = w / h; let dw, dh;
    if (ir > cr) { dh = h; dw = h * ir; } else { dw = w; dh = w / ir; }
    g.drawImage(fpImg, (w - dw) / 2, (h - dh) / 2, dw, dh);
    g.fillStyle = "rgba(8,14,28,0.28)"; g.fillRect(0, 0, w, h);
  } else {
    const grd = g.createLinearGradient(0, 0, 0, h);
    grd.addColorStop(0, "#05070f"); grd.addColorStop(0.45, "#0b1830"); grd.addColorStop(0.72, "#1a3556"); grd.addColorStop(0.9, "#53708f"); grd.addColorStop(1, "#8a9bad");
    g.fillStyle = grd; g.fillRect(0, 0, w, h);
    // stars (fade near horizon, gentle twinkle)
    for (const st of fpStars) {
      const sy = st.y * h; if (sy > horizonY - 10) continue;
      const tw = 0.5 + 0.5 * Math.sin(fpPhase * 0.4 + st.ph), fade = Math.max(0, 1 - sy / Math.max(1, horizonY));
      g.globalAlpha = 0.25 + 0.6 * tw * fade; g.fillStyle = "#dfe8f5";
      g.beginPath(); g.arc(st.x * w, sy, st.rad, 0, 7); g.fill();
    }
    g.globalAlpha = 1;
    // atmospheric haze glow at the horizon
    const hz = g.createLinearGradient(0, horizonY - h * 0.22, 0, horizonY + h * 0.05);
    hz.addColorStop(0, "rgba(90,140,190,0)"); hz.addColorStop(0.7, "rgba(120,160,205,0.16)"); hz.addColorStop(1, "rgba(150,180,215,0.30)");
    g.fillStyle = hz; g.fillRect(0, horizonY - h * 0.22, w, h * 0.27);
  }
  const sc = REAL.selfcal, selA = selIcao && REAL.aircraft.find((x) => x.icao === selIcao), selPt = selA && atTime(selA.track, cursor);
  const selMs = selA && selPt && measDphiAt(selA, cursor);
  fpMultiCols = null;
  // ridge reveal animation (display only): ramp 0->1 over 0.8 s when the beam is switched on
  const now = (typeof performance !== "undefined" ? performance.now() : 0);
  if (showBeam && !fpPrevBeam) fpRevealStart = now; fpPrevBeam = showBeam;
  const reveal = showBeam ? Math.min(1, (now - fpRevealStart) / 800) : 0;
  // nearest measured ridge (at the aircraft's elevation) → angular separation from the ADS-B bearing
  let selRidgeAz = null, selRidgeSep = null;
  if (showBeam && sc && selA && selPt && selMs) {
    const psi = sc.baseline_az_deg, off = sc.offset_deg, K = 360 * sc.D_lam, ce = _cosd(selPt.el); let bD = 1e9;
    for (let m = -14; m <= 14; m++) { const r = (selMs.dp + 360 * m - off) / (K * ce); if (Math.abs(r) > 1) continue; for (const s of [1, -1]) { const az = ((psi + s * _acosd(r)) % 360 + 360) % 360; const d = Math.abs(wrapDeg(az - selPt.az)); if (d < bD) { bD = d; selRidgeAz = az; } } }
    if (bD < 1e8) selRidgeSep = bD;
  }
  // ---- selected aircraft: glowing measured-response field + crisp cyan ridges ----
  if (showBeam && sc && selA && selPt && selMs) {
    g.save(); g.globalAlpha = reveal;
    drawBeamField(g, w, h, [{ dphi: selMs.dp, coh: selMs.co }], sc);
    drawRidges(g, selMs.dp, sc, "rgba(170,250,255,0.95)", 1.5);
    g.restore();
  }
  // ---- Multi-aircraft: a few OTHER aircraft as distinct-coloured ridges (not a blended wash) ----
  if (showBeam && sc && fpAllSky) {
    const PAL = ["#f2b45b", "#5fd38a", "#b07bff", "#ef6f9f", "#5aa9ff"];
    fpMultiCols = []; let n = 0;
    g.save(); g.globalCompositeOperation = "lighter";
    for (const a of REAL.aircraft) {
      if (n >= PAL.length || a.icao === selIcao || !passType(a)) continue;
      const pt = atTime(a.track, cursor); if (!pt) continue;
      const ms = measDphiAt(a, cursor); if (!ms || ms.co < 0.7) continue;
      drawRidges(g, ms.dp, sc, PAL[n], 1.2);
      fpMultiCols.push({ col: PAL[n], cs: a.callsign || a.icao }); n++;
    }
    g.restore();
  }
  // ---- skyline silhouette with lit windows (synthetic sky only) ----
  if (!(fpAR && fpImg)) {
    g.beginPath(); let started = false;
    for (let dx = -fpFov * 0.74; dx <= fpFov * 0.74; dx += 0.4) {
      const az = fpAz + dx, p = fpProject(az, Math.max(-7, skyEl(az)));
      if (!p) continue; if (!started) { g.moveTo(p.x, h); g.lineTo(p.x, p.y); started = true; } else g.lineTo(p.x, p.y);
    }
    g.lineTo(w, h); g.closePath();
    const sg = g.createLinearGradient(0, horizonY - h * 0.1, 0, h); sg.addColorStop(0, "#0a111f"); sg.addColorStop(1, "#05080f");
    g.fillStyle = sg; g.fill();
    g.strokeStyle = "rgba(130,175,215,0.4)"; g.lineWidth = 1.2; g.stroke();
    // windows
    for (const b of (fpEnv || [])) {
      if (!b.wins || !b.wins.length) continue;
      if (Math.abs(wrapDeg(b.az - fpAz)) > fpFov * 0.8) continue;
      const elTop = Math.atan2(b.h - fpAnt, b.dist) * 180 / Math.PI;
      for (const wd of b.wins) {
        const p = fpProject(b.az + wd.daz, elTop * wd.frac); if (!p) continue;
        g.fillStyle = (wd.frac * 7 + b.az) % 5 < 3.2 ? "rgba(255,214,140,0.82)" : "rgba(150,200,255,0.5)";
        g.fillRect(p.x - 1, p.y - 1.5, 2, 3);
      }
    }
  }
  // ---- elevation grid (subtle) ----
  g.strokeStyle = "rgba(170,200,230,0.07)"; g.fillStyle = "#5f7governs".replace("governs", "08a"); g.font = "10px DejaVu Sans, sans-serif"; g.lineWidth = 1;
  for (const e of [5, 10, 15, 20, 30, 45]) { const p = fpProject(fpAz, e); if (!p || p.y < 14 || p.y > horizonY) continue; g.beginPath(); g.moveTo(0, p.y); g.lineTo(w, p.y); g.stroke(); g.fillText(e + "°", 6, p.y - 2); }
  // ---- geometric ADS-B bearing for the selected aircraft (glowing yellow) ----
  if (showCones && selA && selPt) {
    const base = fpProject(selPt.az, Math.max(0, skyEl(selPt.az))), top = fpProject(selPt.az, 42);
    if (base && top) {
      g.save(); g.globalCompositeOperation = "lighter"; g.strokeStyle = "rgba(255,209,102,0.5)"; g.lineWidth = 5; g.beginPath(); g.moveTo(base.x, base.y); g.lineTo(top.x, top.y); g.stroke(); g.restore();
      g.strokeStyle = "rgba(255,221,140,0.95)"; g.lineWidth = 1.6; g.setLineDash([6, 5]); g.beginPath(); g.moveTo(base.x, base.y); g.lineTo(top.x, top.y); g.stroke(); g.setLineDash([]);
    }
  }
  // ---- aircraft (glowing markers + selected trail + target lock) ----
  fpHits = [];
  if (selA) {   // selected trail
    const tr = selA.track.filter((p) => p.t <= cursor && p.t > cursor - 90);
    g.strokeStyle = "rgba(255,255,255,0.5)"; g.lineWidth = 1.4; g.beginPath(); let st2 = false;
    for (const q of tr) { const p = fpProject(q.az, q.el); if (!p) { st2 = false; continue; } st2 ? g.lineTo(p.x, p.y) : (g.moveTo(p.x, p.y), st2 = true); }
    if (st2) g.stroke();
  }
  for (const a of REAL.aircraft) {
    if (!passType(a)) continue;
    const pt = atTime(a.track, cursor); if (!pt) continue;
    const p = fpProject(pt.az, pt.el); if (!p || p.x < -30 || p.x > w + 30 || p.y < -30 || p.y > h + 30) continue;
    const sel = a.icao === selIcao, col = altColor(pt.alt);
    const glow = g.createRadialGradient(p.x, p.y, 0, p.x, p.y, sel ? 16 : 9);
    glow.addColorStop(0, col); glow.addColorStop(0.4, col.replace("rgb", "rgba").replace(")", ",0.45)")); glow.addColorStop(1, "rgba(0,0,0,0)");
    g.save(); g.globalCompositeOperation = "lighter"; g.fillStyle = glow; g.beginPath(); g.arc(p.x, p.y, sel ? 16 : 9, 0, 7); g.fill(); g.restore();
    g.beginPath(); g.arc(p.x, p.y, sel ? 5 : 3, 0, 7); g.fillStyle = sel ? "#ffffff" : col; g.fill();
    if (fpPings) { const age = pingAge(a.icao, cursor); if (age != null) { const rr = (sel ? 8 : 5) + age * 55, al = 1 - age / 0.8; g.save(); g.globalCompositeOperation = "lighter"; g.strokeStyle = `rgba(124,242,255,${(al * 0.7).toFixed(3)})`; g.lineWidth = 2; g.beginPath(); g.arc(p.x, p.y, rr, 0, 7); g.stroke(); g.restore(); } }
    if (sel) {   // target-lock bracket
      const pls = 7 + 2 * Math.sin(fpPhase); g.strokeStyle = "#7cf2ff"; g.lineWidth = 1.6;
      for (const sx of [-1, 1]) for (const sy of [-1, 1]) { g.beginPath(); g.moveTo(p.x + sx * (11 + pls), p.y + sy * (11 + pls) - sy * 6); g.lineTo(p.x + sx * (11 + pls), p.y + sy * (11 + pls)); g.lineTo(p.x + sx * (11 + pls) - sx * 6, p.y + sy * (11 + pls)); g.stroke(); }
    }
    if (sel || fpFov < 55) { g.fillStyle = sel ? "#fff" : "#cbd8e6"; g.font = (sel ? "bold 17px" : "13px") + " DejaVu Sans, sans-serif"; g.textAlign = "center"; if (sel) { g.save(); g.shadowColor = "rgba(0,0,0,0.8)"; g.shadowBlur = 4; } g.fillText(a.callsign || a.icao, p.x, p.y - (sel ? 22 : 9)); if (sel) g.restore(); g.textAlign = "left"; }
    fpHits.push({ icao: a.icao, x: p.x, y: p.y });
  }
  // ---- HUD: compass ribbon (top), reticle, status (bottom), target card ----
  g.fillStyle = "rgba(6,12,22,0.55)"; g.fillRect(0, 0, w, 22);
  const CARD = { 0: "N", 90: "E", 180: "S", 270: "W", 45: "NE", 135: "SE", 225: "SW", 315: "NW" };
  g.strokeStyle = "rgba(160,190,220,0.5)"; g.fillStyle = "#9fb6cc"; g.font = "10px DejaVu Sans, sans-serif"; g.textAlign = "center";
  for (let az = 0; az < 360; az += 5) {
    const dAz = wrapDeg(az - fpAz); if (Math.abs(dAz) > fpFov * 0.55) continue;
    const x = w / 2 + (Math.tan(dAz * Math.PI / 180) / Math.tan(fpFov * Math.PI / 360)) * (w / 2);
    const major = az % 45 === 0; g.beginPath(); g.moveTo(x, 22); g.lineTo(x, 22 - (major ? 9 : 4)); g.stroke();
    if (major) g.fillText(CARD[az] || az + "°", x, 10);
  }
  g.strokeStyle = "rgba(124,242,255,0.8)"; g.lineWidth = 1.4; g.beginPath(); g.moveTo(w / 2, 22); g.lineTo(w / 2 - 5, 30); g.lineTo(w / 2 + 5, 30); g.closePath(); g.stroke();
  g.textAlign = "left";
  if (fpAR) { g.fillStyle = "rgba(242,180,91,0.95)"; g.font = "13px DejaVu Sans, sans-serif"; g.fillText("AR · approximate pose (~level; heading/FOV uncalibrated)", 12, 40); }
  // multi-aircraft colour legend (top-left)
  if (fpMultiCols && fpMultiCols.length) {
    g.font = "13px DejaVu Sans, sans-serif";
    fpMultiCols.forEach((m, i) => { const y = (fpAR ? 62 : 46) + i * 18; g.fillStyle = m.col; g.fillRect(12, y - 9, 13, 4); g.fillStyle = "#dbe6f0"; g.fillText(m.cs, 31, y - 3); });
  }
  // selected aircraft: dashed connector to nearest measured ridge + angular separation
  if (showBeam && selA && selPt && selMs && sc && selRidgeAz != null && reveal > 0.3) {
    const ap = fpProject(selPt.az, selPt.el), rp = fpProject(selRidgeAz, selPt.el);
    if (ap && rp) {
      g.strokeStyle = "rgba(255,255,255,0.8)"; g.lineWidth = 1.4; g.setLineDash([2, 3]); g.beginPath(); g.moveTo(ap.x, ap.y); g.lineTo(rp.x, rp.y); g.stroke(); g.setLineDash([]);
      g.fillStyle = "#e3f0ff"; g.font = "14px DejaVu Sans, sans-serif"; g.textAlign = "center";
      g.save(); g.shadowColor = "rgba(0,0,0,0.8)"; g.shadowBlur = 4;
      g.fillText("Δ " + selRidgeSep.toFixed(1) + "° → nearest 12λ ridge (within-alias)", (ap.x + rp.x) / 2, Math.min(ap.y, rp.y) - 8);
      g.restore(); g.textAlign = "left";
    }
  }
  // compact measured spatial spectrum inset for the selected aircraft (B vs azimuth), synced
  if (showBeam && selA && selPt && selMs && sc) {
    const iw = Math.min(320, w * 0.42), ih = 80, ix = w - iw - 12, iy = h - 46 - ih;
    g.fillStyle = "rgba(6,12,22,0.76)"; g.fillRect(ix, iy, iw, ih);
    g.fillStyle = "#7cf2ff"; g.fillRect(ix, iy, 3, ih);
    g.fillStyle = "#9fe9f2"; g.font = "13px DejaVu Sans, sans-serif"; g.fillText("measured spatial spectrum  B(az)", ix + 10, iy + 17);
    const resp = beamAz(selMs.dp, selMs.co, selPt.el, 260);
    g.strokeStyle = "#4fd1c5"; g.lineWidth = 1.4; g.beginPath(); let st = false;
    for (const r of resp) { const dA = wrapDeg(r.az - fpAz); if (Math.abs(dA) > fpFov / 2) continue; const x = ix + (dA / fpFov + 0.5) * iw; const y = iy + ih - 6 - r.B * (ih - 28); st ? g.lineTo(x, y) : (g.moveTo(x, y), st = true); }
    if (st) g.stroke();
    const axp = ix + (wrapDeg(selPt.az - fpAz) / fpFov + 0.5) * iw;
    if (axp >= ix && axp <= ix + iw) { g.strokeStyle = "#ffd166"; g.lineWidth = 1.6; g.beginPath(); g.moveTo(axp, iy + 22); g.lineTo(axp, iy + ih - 4); g.stroke(); g.fillStyle = "#ffd166"; g.font = "11px DejaVu Sans"; g.fillText("ADS-B", axp + 3, iy + 32); }
  }
  // bottom status bar
  const bg = g.createLinearGradient(0, h - 38, 0, h); bg.addColorStop(0, "rgba(6,12,22,0)"); bg.addColorStop(1, "rgba(6,12,22,0.75)");
  g.fillStyle = bg; g.fillRect(0, h - 38, w, 38);
  g.fillStyle = "#cdd9e6"; g.font = "14px DejaVu Sans, sans-serif";
  g.fillText(`look ${Math.round(fpAz)}° · el ${Math.round(fpEl)}° · ${Math.round(fpFov)}° FOV`, 12, h - 13);
  g.textAlign = "center";
  if (fpSimLive) { g.fillStyle = "#5fd38a"; g.fillText("◉ SIMULATED LIVE — recorded IQ as real-time source (not live hardware)  ·  " + fmtT(cursor), w / 2, h - 13); }
  else { g.fillStyle = "#f2b45b"; g.fillText("▶ RECORDED IQ PLAYBACK — not live  ·  " + fmtT(cursor), w / 2, h - 13); }
  g.textAlign = "left";
  if (fpPings && PINGS) { g.fillStyle = "#7cf2ff"; g.textAlign = "right"; g.fillText("⟳ ATC radar " + PINGS.rpm + " RPM (measured) · flash = real illumination", w - 12, h - 13); g.textAlign = "left"; }
  drawFpLegend(g, w, h);
  // selected target card (top-right)
  if (selA && selPt) {
    const pr2 = predDphiDeg(selPt.az, selPt.el), resid = selMs && pr2 != null ? wrapDeg(selMs.dp - pr2) : null;
    const bi = beamInfo(selA), lines = [];
    lines.push([`▸ ${selA.callsign || selA.icao}`, "#7cf2ff", true]);
    lines.push([`${selPt.az.toFixed(1)}° az · ${selPt.el.toFixed(1)}° el · ${Math.round(selPt.alt / 0.3048).toLocaleString()} ft`, "#cdd9e6"]);
    if (resid != null) lines.push([`inter-channel φ residual ${resid >= 0 ? "+" : ""}${resid.toFixed(1)}° · coh ${selMs.co.toFixed(2)}`, "#f2b45b"]);
    if (selRidgeSep != null) lines.push([`reported ${selPt.az.toFixed(1)}° → nearest 12λ ridge ${selRidgeAz.toFixed(1)}° (Δ${selRidgeSep.toFixed(1)}°, within-alias)`, "#cfe0f0"]);
    if (bi) lines.push([`combining gain ${bi.gain_db >= 0 ? "+" : ""}${bi.gain_db.toFixed(1)} dB (from IQ)`, "#5fd38a"]);
    const bw = 320, bh = 16 + lines.length * 19; g.fillStyle = "rgba(6,12,22,0.74)"; g.fillRect(w - bw - 8, 28, bw, bh);
    g.fillStyle = "#7cf2ff"; g.fillRect(w - bw - 8, 28, 3, bh);
    lines.forEach((ln, i) => { g.fillStyle = ln[1]; g.font = (ln[2] ? "bold 16px" : "14px") + " DejaVu Sans, sans-serif"; g.fillText(ln[0], w - bw, 50 + i * 19); });
  }
  updateBeamLive();
  if (EXPO.tslide) { EXPO.tslide.value = cursor; EXPO.tlabel.textContent = fmtT(cursor); }
}

function fmtT(s) { s = Math.max(0, Math.round(s)); return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; }
function medianR(A) { const s = A.map((a) => a.range_km).sort((x, y) => x - y); const m = s.length >> 1; return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : 0; }
