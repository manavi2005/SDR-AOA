// 3D scene for the Array Designer & Multipath Simulator.
// ENU with z-up: Three position = (East, North, Up) in metres. Markers are kept at
// a roughly constant screen size so a 0.1 m antenna and a 300 m reflector are both
// visible. Antennas/sources/reflectors are draggable; selection calls back to app.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { groupColor } from "./scene.js";

let renderer, camera, scene3, controls, host;
let groups = {};           // object groups we rebuild
let pickables = [];        // meshes that can be selected/dragged
let onSelectCb = null, onDragCb = null;
let dragging = null, dragMode = "en";
const raycaster = new THREE.Raycaster();
const ndc = new THREE.Vector2();
let domeR = 24;            // display radius for far sources (m)
let curScene = null, curSel = null;
let contextLost = false;
const _tmp = new THREE.Vector3();

export function init(hostEl, { onSelect, onDrag } = {}) {
  host = hostEl; onSelectCb = onSelect; onDragCb = onDrag;
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  host.appendChild(renderer.domElement);

  scene3 = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(50, 1, 0.01, 1e6);
  camera.up.set(0, 0, 1);                       // Up = +z (ENU)
  camera.position.set(14, -18, 12);

  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.08;

  scene3.add(new THREE.AmbientLight(0xffffff, 0.75));
  const dl = new THREE.DirectionalLight(0xffffff, 0.6); dl.position.set(20, -30, 40);
  scene3.add(dl);

  groups.static = new THREE.Group(); scene3.add(groups.static);
  groups.ant = new THREE.Group(); scene3.add(groups.ant);
  groups.base = new THREE.Group(); scene3.add(groups.base);
  groups.src = new THREE.Group(); scene3.add(groups.src);
  groups.refl = new THREE.Group(); scene3.add(groups.refl);
  groups.rays = new THREE.Group(); scene3.add(groups.rays);

  buildStatic();
  // recover gracefully if the browser reclaims our WebGL context
  renderer.domElement.addEventListener("webglcontextlost", (e) => { e.preventDefault(); contextLost = true; }, false);
  renderer.domElement.addEventListener("webglcontextrestored", () => {
    contextLost = false; clear(groups.static); buildStatic();
    const w = host.clientWidth, h = host.clientHeight; if (w && h) renderer.setSize(w, h);
    if (curScene) { rebuild(); frame(); }
  }, false);
  renderer.domElement.addEventListener("pointerdown", onPointerDown);
  renderer.domElement.addEventListener("pointermove", onPointerMove);
  window.addEventListener("pointerup", onPointerUp);
  new ResizeObserver(resize).observe(host);
  resize(); animate();
}

let everSized = false;
function resize() {
  const w = host.clientWidth, h = host.clientHeight;
  if (!w || !h) return;
  renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix();
  if (!everSized) { everSized = true; if (curScene) frame(); }  // first real size → frame once
}

// ---- static helpers: ground grid, axes, compass --------------------------- //
function buildStatic() {
  const grid = new THREE.GridHelper(80, 40, 0x24384a, 0x172230);
  grid.rotation.x = Math.PI / 2;                // GridHelper is XZ; rotate to XY (E-N)
  groups.static.add(grid);
  // axes E/N/U
  axis([6, 0, 0], 0xef6f6f, "E"); axis([0, 6, 0], 0x5fd38a, "N"); axis([0, 0, 6], 0x5aa9ff, "U");
  // compass ring
  const ring = new THREE.Mesh(new THREE.RingGeometry(domeR - 0.2, domeR, 96),
    new THREE.MeshBasicMaterial({ color: 0x1d2d3c, side: THREE.DoubleSide, transparent: true, opacity: 0.5 }));
  groups.static.add(ring);
  for (const [lbl, az] of [["N", 0], ["E", 90], ["S", 180], ["W", 270]]) {
    const u = dir(az, 0); groups.static.add(label(lbl, [u.x * domeR, u.y * domeR, 0], "#6b7f93", 0.9));
  }
}
function axis(end, color, name) {
  const g = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(...end)]);
  groups.static.add(new THREE.Line(g, new THREE.LineBasicMaterial({ color })));
  groups.static.add(label(name, end.map((v) => v * 1.08), "#" + color.toString(16).padStart(6, "0"), 0.9));
}
function dir(azDeg, elDeg) {
  const az = azDeg * Math.PI / 180, el = elDeg * Math.PI / 180;
  return new THREE.Vector3(Math.sin(az) * Math.cos(el), Math.cos(az) * Math.cos(el), Math.sin(el));
}

// canvas-texture text sprite (constant screen size handled in animate())
function label(text, pos, color = "#dbe6f0", scale = 1) {
  const c = document.createElement("canvas"); c.width = 256; c.height = 64;
  const x = c.getContext("2d"); x.font = "bold 40px -apple-system,sans-serif";
  x.fillStyle = color; x.textAlign = "center"; x.textBaseline = "middle";
  x.fillText(text, 128, 34);
  const t = new THREE.CanvasTexture(c);
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, transparent: true, depthTest: false }));
  sp.position.set(...pos); sp.userData.baseScale = scale; sp.userData.isLabel = true;
  sp.scale.set(scale * 2, scale * 0.5, 1);
  return sp;
}

// soft additive glow sprite (radial gradient) for a premium look behind markers
let _glowTex = null;
function glowTexture() {
  if (_glowTex) return _glowTex;
  const c = document.createElement("canvas"); c.width = c.height = 128;
  const x = c.getContext("2d");
  const g = x.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, "rgba(255,255,255,0.9)"); g.addColorStop(0.25, "rgba(255,255,255,0.45)");
  g.addColorStop(0.55, "rgba(255,255,255,0.12)"); g.addColorStop(1, "rgba(255,255,255,0)");
  x.fillStyle = g; x.fillRect(0, 0, 128, 128);
  _glowTex = new THREE.CanvasTexture(c); return _glowTex;
}
function glow(color, r = 1.6) {
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({
    map: glowTexture(), color, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false, opacity: 0.85 }));
  sp.userData.keepScreenSize = true; sp.userData.baseR = r; sp.renderOrder = -1;
  return sp;
}

// ---- marker factory (constant screen size) -------------------------------- //
function marker(kind, color, r = 0.4) {
  let geo;
  if (kind === "ant") geo = new THREE.SphereGeometry(r, 20, 16);
  else if (kind === "src") geo = new THREE.ConeGeometry(r, r * 2, 18);
  else geo = new THREE.OctahedronGeometry(r);
  const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({
    color, emissive: color, emissiveIntensity: 0.35, metalness: 0.2, roughness: 0.5 }));
  m.userData.keepScreenSize = true; m.userData.baseR = r;
  return m;
}

// ---- (re)build from a scene dict ------------------------------------------ //
export function render(sc, sel) {
  curScene = sc; curSel = sel;
  domeR = Math.min(90, Math.max(14, maxExtent(sc) * 1.3));  // clamp so far objects don't blow up framing
  rebuild();
}
function maxExtent(sc) {
  let m = 3;
  for (const a of sc.antennas) m = Math.max(m, Math.hypot(a.pos[0], a.pos[1], a.pos[2]));
  for (const r of sc.reflectors || []) if (r.kind !== "ground")
    m = Math.max(m, Math.hypot(r.center[0], r.center[1], r.center[2]));
  return m;
}

function clear(g) { while (g.children.length) { const c = g.children.pop(); c.geometry?.dispose?.(); c.material?.dispose?.(); } }

function rebuild() {
  const sc = curScene; const sel = curSel; pickables = [];
  clear(groups.ant); clear(groups.base); clear(groups.src); clear(groups.refl);
  // antennas
  const ants = sc.antennas.filter((a) => a.enabled || true);
  for (const a of ants) {
    const col = new THREE.Color(groupColor(a.group));
    const m = marker("ant", col, 0.42);
    m.position.set(a.pos[0], a.pos[1], a.pos[2]);
    m.material.opacity = a.enabled ? 1 : 0.3; m.material.transparent = !a.enabled;
    m.userData = { ...m.userData, pick: "antenna", id: a.id };
    if (sel && sel.kind === "antenna" && sel.id === a.id) ringHalo(m, col);
    const gl = glow(col, sel && sel.kind === "antenna" && sel.id === a.id ? 2.4 : 1.7);
    gl.position.set(a.pos[0], a.pos[1], a.pos[2]); groups.ant.add(gl);
    groups.ant.add(m); pickables.push(m);
    groups.ant.add(label(a.id, [a.pos[0], a.pos[1], a.pos[2] + 1.0], "#dbe6f0", 0.7));
  }
  // baselines within coherent groups
  for (let i = 0; i < ants.length; i++) for (let j = i + 1; j < ants.length; j++) {
    if (ants[i].group !== ants[j].group) continue;
    const g = new THREE.BufferGeometry().setFromPoints(
      [new THREE.Vector3(...ants[i].pos), new THREE.Vector3(...ants[j].pos)]);
    groups.base.add(new THREE.Line(g, new THREE.LineBasicMaterial({
      color: 0x5a8ab8, transparent: true, opacity: 0.9 })));
  }
  // sources on the dome
  for (const s of sc.sources) {
    const u = dir(s.az_deg, s.el_deg);
    const p = [u.x * domeR, u.y * domeR, u.z * domeR];
    const m = marker("src", new THREE.Color(0xffd166), 0.5);
    m.position.set(...p); m.lookAt(0, 0, 0);
    m.userData = { ...m.userData, pick: "source", id: s.id };
    if (sel && sel.kind === "source" && sel.id === s.id) ringHalo(m, new THREE.Color(0xffd166));
    const gls = glow(new THREE.Color(0xffd166), 1.9); gls.position.set(...p); groups.src.add(gls);
    groups.src.add(m); pickables.push(m);
    const g = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(...p)]);
    const mat = new THREE.LineDashedMaterial({ color: 0x6a5a2a, dashSize: 1.2, gapSize: 0.8 });
    const ln = new THREE.Line(g, mat); ln.computeLineDistances(); groups.src.add(ln);
    groups.src.add(label(s.id, [p[0], p[1], p[2] + 1.2], "#ffd166", 0.65));
  }
  // reflectors
  for (const r of (sc.reflectors || [])) {
    if (r.kind === "ground") { addGroundPlane(r); continue; }
    if (r.kind === "point") {
      const m = marker("refl", new THREE.Color(0x7aa2c4), 0.5);
      m.position.set(...r.center); m.userData = { ...m.userData, pick: "reflector", id: r.id };
      if (sel && sel.kind === "reflector" && sel.id === r.id) ringHalo(m, new THREE.Color(0x7aa2c4));
      groups.refl.add(m); pickables.push(m);
      groups.refl.add(label(r.id, [r.center[0], r.center[1], r.center[2] + 1.4], "#7aa2c4", 0.6));
      continue;
    }
    addPanel(r, sel);
  }
}

function ringHalo(mesh, color) {
  const h = new THREE.Mesh(new THREE.RingGeometry(0.62, 0.78, 32),
    new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide, transparent: true, opacity: 0.9, depthTest: false }));
  h.userData.keepScreenSize = true; h.userData.baseR = 0.7; h.userData.billboard = true;
  mesh.add(h);
}
function addGroundPlane(r) {
  const s = Math.max(40, domeR * 1.6);
  const grid = new THREE.GridHelper(s, 24, 0x2a4256, 0x16222e);
  grid.rotation.x = Math.PI / 2; grid.position.set(0, 0, r.z0 || 0);
  grid.material.transparent = true; grid.material.opacity = 0.5; grid.userData.isGround = true;
  groups.refl.add(grid);
  const g = new THREE.Mesh(new THREE.PlaneGeometry(s, s),
    new THREE.MeshBasicMaterial({ color: 0x0e1822, transparent: true, opacity: 0.12, side: THREE.DoubleSide }));
  g.position.set(0, 0, (r.z0 || 0) - 0.02); g.userData.isGround = true; groups.refl.add(g);
}
function addPanel(r, sel) {
  const n = new THREE.Vector3(...r.normal).normalize();
  const geo = new THREE.PlaneGeometry(r.size[0], r.size[1]);
  const seld = sel && sel.kind === "reflector" && sel.id === r.id;
  const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({
    color: seld ? 0x9fc2e4 : 0x5a7a90, emissive: 0x1a2a38,
    transparent: true, opacity: 0.55, side: THREE.DoubleSide,
    metalness: 0.3, roughness: 0.6 }));
  mesh.position.set(...r.center);
  const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), n);
  mesh.quaternion.copy(q);
  mesh.userData = { pick: "reflector", id: r.id };
  groups.refl.add(mesh); pickables.push(mesh);
  // normal arrow
  const ar = new THREE.ArrowHelper(n, new THREE.Vector3(...r.center), Math.max(4, r.size[0] * 0.25), 0x7aa2c4, 2, 1.2);
  groups.refl.add(ar);
  groups.refl.add(label(r.id, [r.center[0], r.center[1], r.center[2] + r.size[1] / 2 + 1.5], "#7aa2c4", 0.6));
}

// ---- propagation rays (multipath lab) ------------------------------------- //
export function setRays(data) {
  clear(groups.rays);
  if (!data || !data.paths) return;
  const antPos = new THREE.Vector3(...data.antenna);
  const u = dir(data.az, data.el);
  for (const p of data.paths) {
    if (p.kind === "direct") {
      line(antPos, antPos.clone().add(u.clone().multiplyScalar(domeR)), 0x5fd38a, false, 2);
    } else if (p.reflection_point) {
      const rp = new THREE.Vector3(...p.reflection_point);
      line(antPos, rp, 0xf2a45b, false, 2);
      line(rp, rp.clone().add(u.clone().multiplyScalar(domeR * 0.6)), 0xf2a45b, true, 1);
    }
  }
}
function line(a, b, color, dashed, w) {
  const g = new THREE.BufferGeometry().setFromPoints([a, b]);
  const mat = dashed ? new THREE.LineDashedMaterial({ color, dashSize: 1.0, gapSize: 0.7 })
    : new THREE.LineBasicMaterial({ color, linewidth: w || 1 });
  const ln = new THREE.Line(g, mat); if (dashed) ln.computeLineDistances();
  groups.rays.add(ln);
}

// ---- picking & dragging --------------------------------------------------- //
function setNdc(e) {
  const r = renderer.domElement.getBoundingClientRect();
  ndc.x = ((e.clientX - r.left) / r.width) * 2 - 1;
  ndc.y = -((e.clientY - r.top) / r.height) * 2 + 1;
}
function onPointerDown(e) {
  setNdc(e); raycaster.setFromCamera(ndc, camera);
  const hit = raycaster.intersectObjects(pickables, false)[0];
  if (!hit) return;
  const ud = hit.object.userData;
  onSelectCb?.(ud.pick, ud.id);
  if (ud.pick === "antenna" || ud.pick === "reflector" || ud.pick === "source") {
    dragging = { pick: ud.pick, id: ud.id };
    dragMode = e.shiftKey ? "u" : "en";
    controls.enabled = false;
  }
}
function onPointerMove(e) {
  if (!dragging) return;
  setNdc(e); raycaster.setFromCamera(ndc, camera);
  if (dragging.pick === "source") {
    // move the source over the dome -> update az/el
    const p = planeHit(new THREE.Vector3(0, 0, 0)); if (!p) return;
    const v = p.clone().normalize();
    const az = (Math.atan2(v.x, v.y) * 180 / Math.PI + 360) % 360;
    const el = Math.max(0, Math.asin(THREE.MathUtils.clamp(v.z, -1, 1)) * 180 / Math.PI);
    onDragCb?.("source", dragging.id, { az_deg: az, el_deg: el });
    return;
  }
  const obj = pickables.find((o) => o.userData.id === dragging.id && o.userData.pick === dragging.pick);
  if (!obj) return;
  if (dragMode === "u") {
    const cam = camera.position.clone().sub(obj.position); cam.z = 0;
    const p = planeHitVertical(obj.position, cam.normalize()); if (!p) return;
    onDragCb?.(dragging.pick, dragging.id, { up: p.z });
  } else {
    const p = planeHit(new THREE.Vector3(0, 0, obj.position.z)); if (!p) return;
    onDragCb?.(dragging.pick, dragging.id, { e: p.x, n: p.y });
  }
}
function onPointerUp() { dragging = null; controls.enabled = true; }
function planeHit(pointOnPlane) {
  const pl = new THREE.Plane(new THREE.Vector3(0, 0, 1), -pointOnPlane.z);
  const t = new THREE.Vector3(); return raycaster.ray.intersectPlane(pl, t) ? t : null;
}
function planeHitVertical(origin, normal) {
  const pl = new THREE.Plane(normal.clone(), -normal.dot(origin));
  const t = new THREE.Vector3(); return raycaster.ray.intersectPlane(pl, t) ? t : null;
}

export function focus() { controls.target.set(0, 0, 0); controls.update(); }

// Fit the camera to the physical array (antennas + reflector panels/markers),
// ignoring the helper grid and the far sky-dome sources. Aspect-aware: a narrow
// (portrait) viewport is fit by its horizontal FOV so wide content isn't clipped.
export function frame() {
  const box = new THREE.Box3();
  groups.ant.traverse((o) => { if (o.isMesh) box.expandByObject(o); });
  groups.refl.traverse((o) => { if ((o.isMesh || o.isLine) && !o.userData.isGround) box.expandByObject(o); });
  if (box.isEmpty()) box.setFromCenterAndSize(new THREE.Vector3(), new THREE.Vector3(6, 6, 6));
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  const c = sphere.center.clone();
  const R = Math.max(sphere.radius, 2.2);

  const aspect = camera.aspect || 1;
  const vfov = camera.fov * Math.PI / 180;
  const hfov = 2 * Math.atan(Math.tan(vfov / 2) * aspect);
  const fit = Math.min(vfov, hfov);                 // fit by the tighter axis
  const dist = (R / Math.sin(fit / 2)) * 1.18;      // 1.18 = breathing room

  const dir = new THREE.Vector3(0.55, -0.95, 0.55).normalize();
  camera.position.copy(c).add(dir.multiplyScalar(dist));
  controls.target.copy(c);
  controls.minDistance = R * 0.3; controls.maxDistance = Math.max(600, dist * 8);
  controls.update();
}
export function showRays(on) { groups.rays.visible = on; }

// ---- render loop: keep markers/labels at ~constant screen size ------------ //
function animate() {
  requestAnimationFrame(animate);
  if (contextLost || host.offsetParent === null) return;   // skip while hidden
  controls.update();
  // constant screen size: scale by this object's distance to the camera, not to
  // the world origin, so markers stay the same pixel size wherever the array sits.
  scene3.traverse((o) => {
    if (o.userData?.keepScreenSize) {
      const dist = camera.position.distanceTo(o.getWorldPosition(_tmp));
      const r = o.userData.baseR || 0.4;
      const k = dist * 0.026 * (r / 0.42);
      o.scale.setScalar(k / (o.parent?.scale?.x || 1));
    }
    if (o.userData?.isLabel) {
      const dist = camera.position.distanceTo(o.getWorldPosition(_tmp));
      const sc = (o.userData.baseScale || 1) * dist * 0.040;
      o.scale.set(sc * 2, sc * 0.5, 1);
    }
    if (o.userData?.billboard) o.quaternion.copy(camera.quaternion);
  });
  renderer.render(scene3, camera);
}
