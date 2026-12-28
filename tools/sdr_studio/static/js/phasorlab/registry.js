// phasorlab/registry.js — client loader for the scientific claim registry and
// the measurement-to-physics traces. Makes CLAIM_REGISTRY.json a live, browsable
// provenance layer (correction/items 3 & 4).
let _reg = null, _tr = null;

export async function loadRegistry() {
  if (!_reg) _reg = await (await fetch("data/claim_registry.json")).json();
  return _reg;
}
export async function loadTraces() {
  if (!_tr) _tr = await (await fetch("data/traces.json")).json();
  return _tr;
}
export function getClaim(reg, id) {
  return (reg.claims || []).find((c) => c.id === id) || null;
}
// colour a status with the shared badge vocabulary.
export const STATUS_CSS = {
  EMPIRICALLY_VERIFIED: "verified", EMPIRICALLY_OBSERVED: "preliminary",
  SYNTHETICALLY_VERIFIED: "sim", MODEL_DEPENDENT: "partial",
  HYPOTHESIS: "partial", UNVERIFIED: "negative", RETRACTED: "negative",
};
export function statusLabel(s) { return (s || "").replace(/_/g, " ").toLowerCase(); }
