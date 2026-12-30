// Plotly wrappers with the Studio dark theme.
const FONT = { color: "#9fb2c4", family: "-apple-system,sans-serif", size: 11 };
const AX = { gridcolor: "#1b2836", zerolinecolor: "#2d4053", linecolor: "#2d4053",
  tickfont: FONT, titlefont: { ...FONT, size: 11 } };

export function baseLayout(title, over = {}) {
  return {
    title: { text: title, font: { ...FONT, size: 13, color: "#dbe6f0" }, x: 0.02, y: 0.97 },
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: FONT, margin: { l: 48, r: 14, t: 32, b: 38 },
    xaxis: { ...AX }, yaxis: { ...AX },
    showlegend: false, ...over,
  };
}
const CFG = { displayModeBar: false, responsive: true };

export function draw(host, data, layout) {
  Plotly.react(host, data, layout, CFG);
}
export function makePlot(hostGrid, id, wide) {
  const d = document.createElement("div");
  d.className = "plot" + (wide ? " wide" : ""); d.id = id;
  hostGrid.append(d); return d;
}
export const COL = { a: "#4fd1c5", b: "#5aa9ff", warn: "#f2b45b", bad: "#ef6f6f",
  good: "#5fd38a", src: "#ffd166", mut: "#6b7f93", line: "#2d4053" };

// ---- shared 3D (WebGL) helpers -------------------------------------------- //
const CFG3 = { displayModeBar: false, responsive: true };

// Gentle auto-orbit of a gl3d plot's camera. Stops the moment the user grabs it
// (mousedown/touch), and self-terminates when the plot is removed/purged.
export function autoRotate(host, { period = 26 } = {}) {
  let stopped = false, raf = 0, last = 0, acc = 0;
  const w = (2 * Math.PI) / period;          // rad/s
  const cam = host._fullLayout?.scene?.camera?.eye || { x: 1.5, y: 1.5, z: 1.0 };
  const rxy = Math.hypot(cam.x, cam.y) || 2.1, z = cam.z ?? 1.0;
  let angle = Math.atan2(cam.y, cam.x);
  const stop = () => { stopped = true; if (raf) cancelAnimationFrame(raf); host.removeEventListener("mousedown", stop); host.removeEventListener("touchstart", stop); host.removeEventListener("wheel", stop); };
  host.addEventListener("mousedown", stop, { once: true });
  host.addEventListener("touchstart", stop, { once: true });
  host.addEventListener("wheel", stop, { once: true });
  function tick(now) {
    if (stopped) return;
    if (!host.isConnected || !host._fullLayout) { stop(); return; }
    if (!last) last = now;
    const dt = (now - last) / 1000; last = now; acc += dt;
    if (acc >= 0.04) {                        // ~25 fps relayout, smooth but light
      angle += w * acc; acc = 0;
      try { window.Plotly.relayout(host, { "scene.camera.eye": { x: rxy * Math.cos(angle), y: rxy * Math.sin(angle), z } }); }
      catch (e) { stop(); return; }
    }
    raf = requestAnimationFrame(tick);
  }
  raf = requestAnimationFrame(tick);
  return stop;
}
function ax3(title) {
  return { title: { text: title || "", font: { color: "#6b7f93", size: 10 } },
    gridcolor: "#1b2836", zerolinecolor: "#2d4053", showbackground: true,
    backgroundcolor: "rgba(10,16,24,0.35)", tickfont: { color: "#54687c", size: 8 } };
}
export function scene3dLayout(title, { xlabel, ylabel, zlabel, cube, eye } = {}) {
  return {
    title: { text: title, font: { color: "#dbe6f0", size: 13 }, x: 0.02, y: 0.98 },
    paper_bgcolor: "rgba(0,0,0,0)", margin: { l: 0, r: 0, t: 30, b: 0 },
    scene: { aspectmode: cube ? "cube" : "auto", xaxis: ax3(xlabel), yaxis: ax3(ylabel), zaxis: ax3(zlabel),
      camera: { eye: eye || { x: 1.6, y: 1.6, z: 1.1 } }, bgcolor: "rgba(0,0,0,0)" },
  };
}

// Spherical directivity balloon over an az x el grid (upper hemisphere).
// pdb is [el][az] in dB (peak-normalised). Radius = clamped (dB-floor)/(0-floor).
// Translucent shell + wireframe mesh so the inner lobes/nulls read through; optional
// `rays` [{az, el, color, label}] pierce the balloon to mark look directions.
export function balloon3d(host, { az, el, pdb, title, floor = -30, colorscale = "Jet", rays = [], opacity = 0.9, spin = true }) {
  const D2R = Math.PI / 180, X = [], Y = [], Z = [], C = [];
  for (let i = 0; i < el.length; i++) {
    const xr = [], yr = [], zr = [], cr = [];
    const ce = Math.cos(el[i] * D2R), se = Math.sin(el[i] * D2R);
    for (let j = 0; j < az.length; j++) {
      const db = pdb[i][j];
      const r = Math.max(0.015, Math.min(1, (db - floor) / (0 - floor)));
      const sa = Math.sin(az[j] * D2R), ca = Math.cos(az[j] * D2R);
      xr.push(r * sa * ce); yr.push(r * ca * ce); zr.push(r * se); cr.push(db);
    }
    X.push(xr); Y.push(yr); Z.push(zr); C.push(cr);
  }
  const data = [{
    type: "surface", x: X, y: Y, z: Z, surfacecolor: C, colorscale, cmin: floor, cmax: 0, opacity,
    colorbar: { title: { text: "dB", font: { color: "#9fb2c4", size: 10 } }, tickfont: { color: "#6b7f93", size: 9 }, len: 0.6, thickness: 10, x: 0.98 },
    contours: {
      x: { show: true, color: "rgba(226,237,246,0.09)", width: 1 },
      y: { show: true, color: "rgba(226,237,246,0.09)", width: 1 },
      z: { show: false },
    },
    lighting: { ambient: 0.55, diffuse: 0.85, specular: 0.4, roughness: 0.32, fresnel: 0.7 },
    lightposition: { x: 120, y: 140, z: 240 },
    hovertemplate: "%{surfacecolor:.1f} dB<extra></extra>",
  }];
  for (const ry of rays) {
    const sa = Math.sin(ry.az * D2R), ca = Math.cos(ry.az * D2R), ce = Math.cos(ry.el * D2R), se = Math.sin(ry.el * D2R);
    const L = 1.28, ux = sa * ce, uy = ca * ce, uz = se;
    data.push({
      type: "scatter3d", mode: "lines", x: [0, ux * L], y: [0, uy * L], z: [0, uz * L],
      line: { color: ry.color, width: 6 }, hoverinfo: "text", text: ry.label, name: ry.label, showlegend: false,
    });
    data.push({
      type: "scatter3d", mode: "markers+text", x: [ux * L], y: [uy * L], z: [uz * L],
      marker: { color: ry.color, size: 4, symbol: "diamond" }, text: [ry.label],
      textposition: "top center", textfont: { color: ry.color, size: 10 }, hoverinfo: "text", showlegend: false,
    });
  }
  Plotly.react(host, data, scene3dLayout(title, { xlabel: "East", ylabel: "North", zlabel: "Up", cube: true, eye: { x: 1.5, y: 1.5, z: 1.0 } }), CFG3)
    .then(() => { if (spin !== false) autoRotate(host); });
}

// Terrain surface z = f(x,y). x,y are 1-D axes; z is [ny][nx]. markers: [{x,y,z,color,symbol,name}]
export function surface3d(host, { x, y, z, title, xlabel, ylabel, zlabel, colorscale = "Viridis", reverse = false, markers = [] }) {
  const data = [{
    type: "surface", x, y, z, colorscale, reversescale: reverse,
    colorbar: { title: { text: zlabel || "", font: { color: "#9fb2c4", size: 10 } }, tickfont: { color: "#6b7f93", size: 9 }, len: 0.6, thickness: 10, x: 0.98 },
    contours: { z: { show: true, usecolormap: true, project: { z: true }, width: 1 } },
    lighting: { ambient: 0.8, diffuse: 0.5, specular: 0.1 }, hidesurface: false, showlegend: false,
  }];
  for (const m of markers) data.push({
    type: "scatter3d", mode: "markers+text", name: m.name, x: [m.x], y: [m.y], z: [m.z],
    marker: { color: m.color, size: 5, symbol: m.symbol || "circle", line: { color: "#000", width: 1 } },
    text: [m.name], textposition: "top center", textfont: { color: m.color, size: 10 }, hoverinfo: "text",
  });
  const layout = scene3dLayout(title, { xlabel, ylabel, zlabel });
  layout.showlegend = markers.length > 0;
  layout.legend = { font: { color: "#9fb2c4", size: 10 }, x: 0.8, y: 0.95, bgcolor: "rgba(10,16,24,0.5)" };
  Plotly.react(host, data, layout, CFG3);
}
