// Shared scene store — the single source of truth every lab reads & mutates.
// Subscribers are notified on any change so the 3D view and panels stay in sync.

const GROUP_COLORS = { A: "#4fd1c5", B: "#f2a45b", C: "#b07bff", D: "#ef6f9f" };
export function groupColor(g) { return GROUP_COLORS[g] || "#8aa0b4"; }

const listeners = new Set();
let scene = null;              // the current scene dict (mirrors engine Scene.to_dict)
let selection = { kind: null, id: null };   // selected object in the 3D view

export const Store = {
  get() { return scene; },
  set(s, origin) { scene = s; emit(origin); },
  patch(fn, origin) { fn(scene); emit(origin); },
  subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  selection() { return selection; },
  select(kind, id) { selection = { kind, id }; emit("selection"); },
  clearSelect() { selection = { kind: null, id: null }; emit("selection"); },
};

function emit(origin) { for (const fn of listeners) fn(scene, origin); }

// ---- scene helpers -------------------------------------------------------- //
export function lambda() { return 299792458.0 / scene.carrier_hz; }

export function nextId(prefix, arr, field = "id") {
  let i = 1, ids = new Set(arr.map((x) => x[field]));
  while (ids.has(prefix + i)) i++;
  return prefix + i;
}

export function addAntenna() {
  const lam = lambda();
  const a = { id: nextId("RX", scene.antennas), pos: [scene.antennas.length * lam, 0, 0],
    enabled: true, group: "A", gain_dbi: 0, pattern: "isotropic", pattern_n: 1,
    polarization: "V", pc_offset: [0, 0, 0], pos_sigma: 0, locked: false };
  scene.antennas.push(a); emit("antenna-add"); return a;
}
export function removeAntenna(id) {
  scene.antennas = scene.antennas.filter((a) => a.id !== id); emit("antenna-remove");
}
export function addSource() {
  const s = { id: nextId("AC", scene.sources), kind: "aircraft", az_deg: 250, el_deg: 6,
    range_m: 15000, power_dbm: -60, carrier_offset_hz: 0, trajectory: [] };
  scene.sources.push(s); emit("source-add"); return s;
}
export function removeSource(id) {
  scene.sources = scene.sources.filter((s) => s.id !== id); emit("source-remove");
}
export function addReflector(kind = "finite_plane") {
  const r = { id: nextId("R", scene.reflectors), kind,
    center: [0, 80, 15], normal: [0, -1, 0.1], size: [60, 30], z0: -2,
    gamma_amp: 0.4, gamma_phase_deg: 160, roughness_m: 0.02, enabled: true };
  scene.reflectors.push(r); emit("reflector-add"); return r;
}
export function removeReflector(id) {
  scene.reflectors = scene.reflectors.filter((r) => r.id !== id); emit("reflector-remove");
}
export function setReflectors(list) {   // bulk replace (e.g. an imported environment)
  scene.reflectors = (list || []).map((r) => ({ ...r })); emit("reflector-set");
}
export function addReflectors(list) {    // bulk append
  for (const r of (list || [])) scene.reflectors.push({ ...r });
  emit("reflector-add");
}
export function ensureGroup(id) {
  if (!scene.groups.some((g) => g.id === id))
    scene.groups.push({ id, coherent: true, phase_offset_deg: 0, gain_db: 0,
      timing_skew_ns: 0, lo_offset_hz: 0, phase_noise_deg: 0, iq_imbalance_db: 0, iq_phase_deg: 0 });
}
