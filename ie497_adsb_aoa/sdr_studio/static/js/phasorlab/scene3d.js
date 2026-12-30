// phasorlab/scene3d.js — reusable immersive Three.js world for PhasorLab playground
// flagships (Antenna Builder, Invisible Sky, …). Near-fullscreen scene: dusk sky,
// graphite rooftop, Chicago-ish skyline silhouette, atmospheric fog, orbit camera,
// raycast direct-manipulation drag, and an animation loop. ENU coordinates (x=E,
// y=N, z=Up). Pure visual framework — all SCIENCE lives in the labs/engines that
// drive it; illustrative elements are tagged by the caller.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const DEG = Math.PI / 180;

export function createPlayground(host, opts = {}) {
  const worldR = opts.worldR || 14;        // scene "radius" in world units
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setClearColor(0x070b12, 1);
  host.appendChild(renderer.domElement);
  renderer.domElement.style.display = "block";

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0x0a1020, worldR * 1.6, worldR * 6.5);

  const camera = new THREE.PerspectiveCamera(48, 1, 0.01, 1e6);
  camera.up.set(0, 0, 1);
  camera.position.set(worldR * 0.9, -worldR * 1.25, worldR * 0.72);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.08;
  controls.minDistance = worldR * 0.25; controls.maxDistance = worldR * 6;
  controls.maxPolarAngle = Math.PI * 0.52;    // don't go under the roof
  controls.target.set(0, 0, worldR * 0.18);

  // ---- lighting: dusk ----
  scene.add(new THREE.AmbientLight(0x4a5a78, 0.9));
  const key = new THREE.DirectionalLight(0xffd9a8, 1.15); key.position.set(-worldR, -worldR * 0.6, worldR * 0.9); scene.add(key);
  const fill = new THREE.DirectionalLight(0x6aa0ff, 0.5); fill.position.set(worldR, worldR, worldR * 0.5); scene.add(fill);
  const rim = new THREE.PointLight(0x7fe9d6, 0.6, worldR * 8); rim.position.set(0, 0, worldR * 1.2); scene.add(rim);

  const groups = {};
  for (const g of ["sky", "ground", "city", "static", "ant", "base", "field", "cones", "air", "waves", "fx", "ui"]) {
    groups[g] = new THREE.Group(); scene.add(groups[g]);
  }

  if (opts.sky !== false) buildSky(scene, groups.sky, worldR);
  if (opts.rooftop !== false) buildRooftop(groups.ground, worldR);
  if (opts.city !== false) buildSkyline(groups.city, worldR);

  // ---- raycast drag -------------------------------------------------------- //
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  const dragPlane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);  // z=0 roof plane
  const hit = new THREE.Vector3();
  let draggables = [], dragging = null, onDragCb = null, onSelectCb = null, hoverEnabled = true;

  function setNdc(e) {
    const r = renderer.domElement.getBoundingClientRect();
    ndc.x = ((e.clientX - r.left) / r.width) * 2 - 1;
    ndc.y = -((e.clientY - r.top) / r.height) * 2 + 1;
  }
  function pick() {
    ray.setFromCamera(ndc, camera);
    const hits = ray.intersectObjects(draggables, true);
    if (!hits.length) return null;
    let o = hits[0].object; while (o && !o.userData.draggableRoot && o.parent) o = o.parent;
    return o && o.userData.draggableRoot ? o : null;
  }
  function onDown(e) {
    setNdc(e); const o = pick();
    if (o) {
      dragging = o; controls.enabled = false;
      if (onSelectCb) onSelectCb(o.userData.id);
      e.preventDefault();
    } else if (onSelectCb) onSelectCb(null);
  }
  function onMove(e) {
    if (!dragging) return;
    setNdc(e); ray.setFromCamera(ndc, camera);
    if (ray.ray.intersectPlane(dragPlane, hit)) {
      const lim = worldR * 0.95;
      hit.x = Math.max(-lim, Math.min(lim, hit.x));
      hit.y = Math.max(-lim, Math.min(lim, hit.y));
      dragging.position.x = hit.x; dragging.position.y = hit.y;
      if (onDragCb) onDragCb(dragging.userData.id, [hit.x, hit.y, dragging.position.z]);
    }
  }
  function onUp() { if (dragging) { dragging = null; controls.enabled = true; } }
  renderer.domElement.addEventListener("pointerdown", onDown);
  renderer.domElement.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", onUp);

  // ---- resize + loop ------------------------------------------------------- //
  function resize() {
    const w = host.clientWidth, h = host.clientHeight; if (!w || !h) return;
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  }
  const ro = new ResizeObserver(resize); ro.observe(host); resize();

  let raf = 0, stopped = false, t0 = performance.now(), onFrameCb = null, spin = false;
  function animate() {
    if (stopped) return;
    raf = requestAnimationFrame(animate);
    const t = (performance.now() - t0) / 1000;
    if (spin && !dragging) { controls.autoRotate = true; controls.autoRotateSpeed = 0.35; }
    controls.update();
    if (onFrameCb) { try { onFrameCb(t); } catch (e) {} }
    renderer.render(scene, camera);
  }
  animate();

  renderer.domElement.addEventListener("webglcontextlost", (e) => { e.preventDefault(); stopped = true; });
  renderer.domElement.addEventListener("webglcontextrestored", () => { stopped = false; animate(); });

  return {
    THREE, scene, camera, controls, renderer, groups, worldR,
    setDraggables(list) { draggables = list; },
    onDrag(cb) { onDragCb = cb; },
    onSelect(cb) { onSelectCb = cb; },
    onFrame(cb) { onFrameCb = cb; },
    setSpin(v) { spin = v; if (!v) controls.autoRotate = false; },
    frame() { renderer.render(scene, camera); },
    clearGroup(name) { clear(groups[name]); },
    fit(center = [0, 0, 0], dist = worldR * 1.8) {
      controls.target.set(center[0], center[1], center[2]);
      camera.position.set(center[0] + dist * 0.6, center[1] - dist * 0.85, center[2] + dist * 0.5);
      controls.update();
    },
    dispose() {
      stopped = true; cancelAnimationFrame(raf); ro.disconnect();
      renderer.domElement.removeEventListener("pointerdown", onDown);
      renderer.domElement.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      try { renderer.dispose(); } catch (e) {}
      try { renderer.forceContextLoss(); } catch (e) {}
      if (renderer.domElement.parentElement === host) host.removeChild(renderer.domElement);
    },
  };
}

export function clear(group) { while (group.children.length) { const c = group.children.pop(); c.geometry?.dispose?.(); c.material?.dispose?.(); group.remove(c); } }

// ---- environment builders ------------------------------------------------- //
function buildSky(scene, g, R) {
  // vertical dusk gradient on a big backside sphere (midnight-blue → warm horizon)
  const c = document.createElement("canvas"); c.width = 8; c.height = 256;
  const ctx = c.getContext("2d"); const grd = ctx.createLinearGradient(0, 0, 0, 256);
  grd.addColorStop(0.0, "#05070e"); grd.addColorStop(0.5, "#0b1526"); grd.addColorStop(0.82, "#1b2a44");
  grd.addColorStop(0.93, "#3a3550"); grd.addColorStop(1.0, "#6b4a52");
  ctx.fillStyle = grd; ctx.fillRect(0, 0, 8, 256);
  const tex = new THREE.CanvasTexture(c);
  const dome = new THREE.Mesh(new THREE.SphereGeometry(R * 9, 32, 24),
    new THREE.MeshBasicMaterial({ map: tex, side: THREE.BackSide, fog: false, depthWrite: false }));
  dome.rotation.x = Math.PI / 2; g.add(dome);
  // stars (points high in the dome)
  const N = 320, pos = new Float32Array(N * 3);
  for (let i = 0; i < N; i++) {
    const az = Math.random() * Math.PI * 2, el = (0.12 + Math.random() * 0.78) * Math.PI / 2, rr = R * 8;
    pos[i * 3] = rr * Math.cos(el) * Math.sin(az); pos[i * 3 + 1] = rr * Math.cos(el) * Math.cos(az); pos[i * 3 + 2] = rr * Math.sin(el);
  }
  const sg = new THREE.BufferGeometry(); sg.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.add(new THREE.Points(sg, new THREE.PointsMaterial({ color: 0xbcd0e8, size: R * 0.03, sizeAttenuation: true, transparent: true, opacity: 0.8, fog: false })));
}

function buildRooftop(g, R) {
  // roof slab
  const roof = new THREE.Mesh(new THREE.BoxGeometry(R * 1.7, R * 1.7, 0.35),
    new THREE.MeshStandardMaterial({ color: 0x141b26, roughness: 0.92, metalness: 0.05 }));
  roof.position.z = -0.18; g.add(roof);
  // subtle grid lines on the roof
  const grid = new THREE.GridHelper(R * 1.7, 24, 0x2a3f55, 0x18242f);
  grid.rotation.x = Math.PI / 2; grid.position.z = 0.002; g.add(grid);
  // parapet walls
  const wallMat = new THREE.MeshStandardMaterial({ color: 0x1a2432, roughness: 0.85 });
  const L = R * 1.7, h = R * 0.1, t = R * 0.05;
  for (const [x, y, w, d] of [[0, L / 2, L, t], [0, -L / 2, L, t], [L / 2, 0, t, L], [-L / 2, 0, t, L]]) {
    const wall = new THREE.Mesh(new THREE.BoxGeometry(w, d, h), wallMat); wall.position.set(x, y, h / 2); g.add(wall);
  }
  // a couple of HVAC boxes (illustrative rooftop clutter)
  const hv = new THREE.MeshStandardMaterial({ color: 0x20303f, roughness: 0.8 });
  for (const [x, y, s] of [[-R * 0.55, R * 0.5, R * 0.18], [R * 0.6, -R * 0.45, R * 0.13]]) {
    const b = new THREE.Mesh(new THREE.BoxGeometry(s, s, s * 0.7), hv); b.position.set(x, y, s * 0.35); g.add(b);
  }
}

function buildSkyline(g, R) {
  // ring of extruded building silhouettes at the horizon, with scattered lit windows
  const far = R * 4.2, mat = new THREE.MeshStandardMaterial({ color: 0x0c1420, roughness: 1, metalness: 0 });
  const winGeo = new THREE.BufferGeometry(); const winPos = [];
  for (let i = 0; i < 70; i++) {
    const az = (i / 70) * Math.PI * 2 + (Math.random() - 0.5) * 0.04;
    const w = R * (0.18 + Math.random() * 0.2), h = R * (0.4 + Math.random() * 1.7), d = R * 0.3;
    const b = new THREE.Mesh(new THREE.BoxGeometry(w, d, h), mat);
    b.position.set(far * Math.sin(az), far * Math.cos(az), h / 2 - R * 0.2);
    b.rotation.z = -az; g.add(b);
    // lit windows as emissive points on the face
    const rows = Math.floor(h / (R * 0.12)), cols = Math.max(2, Math.floor(w / (R * 0.06)));
    for (let r = 0; r < rows; r++) for (const cc of [0, 1, 2, 3]) {
      if (Math.random() > 0.22) continue;
      const lx = (-w / 2 + (cc + 0.5) * (w / 4)), lz = -h / 2 + (r + 0.5) * (h / rows);
      winPos.push(b.position.x + lx * Math.cos(-az), b.position.y - lx * Math.sin(-az) + d * 0.5, b.position.z + lz);
    }
  }
  winGeo.setAttribute("position", new THREE.Float32BufferAttribute(winPos, 3));
  g.add(new THREE.Points(winGeo, new THREE.PointsMaterial({ color: 0xffcf8a, size: R * 0.05, transparent: true, opacity: 0.85, fog: true })));
}

// ---- reusable object makers ---------------------------------------------- //
export function makeAntenna(THREE, { r = 0.16, h = 1.4, color = 0x7fe9d6 } = {}) {
  const grp = new THREE.Group();
  const base = new THREE.Mesh(new THREE.CylinderGeometry(r * 1.8, r * 2.2, h * 0.14, 16),
    new THREE.MeshStandardMaterial({ color: 0x33424f, roughness: 0.7, metalness: 0.4 }));
  base.rotation.x = Math.PI / 2; base.position.z = h * 0.07; grp.add(base);
  const whip = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.28, r * 0.42, h, 12),
    new THREE.MeshStandardMaterial({ color: 0xcfe6f2, roughness: 0.3, metalness: 0.7 }));
  whip.rotation.x = Math.PI / 2; whip.position.z = h * 0.5 + h * 0.07; grp.add(whip);
  const tip = new THREE.Mesh(new THREE.SphereGeometry(r * 0.9, 16, 12),
    new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 1.4, roughness: 0.3 }));
  tip.position.z = h + h * 0.07; grp.add(tip);
  return grp;
}

// glowing billboard sprite (for selection halos / markers)
export function glowSprite(THREE, color = 0x7fe9d6, size = 1) {
  const c = document.createElement("canvas"); c.width = c.height = 64;
  const g = c.getContext("2d"); const grd = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  const hex = "#" + color.toString(16).padStart(6, "0");
  grd.addColorStop(0, hex); grd.addColorStop(0.3, hex + "aa"); grd.addColorStop(1, hex + "00");
  g.fillStyle = grd; g.fillRect(0, 0, 64, 64);
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
  sp.scale.set(size, size, 1); return sp;
}
