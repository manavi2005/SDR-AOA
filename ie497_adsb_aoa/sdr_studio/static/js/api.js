// Thin JSON API client for the Studio backend.
async function post(path, body) {
  const r = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const j = await r.json();
  if (j && j.error) throw new Error(j.error);
  return j;
}
async function get(path) {
  const r = await fetch(path);
  return r.json();
}

export const API = {
  presets: () => get("/api/presets"),
  preset: (key) => post("/api/preset", { key }),
  geometry: (scene) => post("/api/geometry", { scene }),
  interchannel: (scene, p) => post("/api/propagation/interchannel", { scene, ...p }),
  sky: (scene, p) => post("/api/propagation/sky", { scene, ...p }),
  freqresp: (scene, p) => post("/api/propagation/freqresp", { scene, ...p }),
  beam: (scene, p) => post("/api/beamforming/pattern", { scene, ...p }),
  localize: (scene, p) => post("/api/localization/run", { scene, ...p }),
  observability: (scene, p) => post("/api/observability/analyze", { scene, ...p }),
  waveform: (p) => post("/api/waveform/generate", { ...p }),
  detection: (p) => post("/api/detection/roc", { ...p }),
  traffic: (p) => post("/api/traffic/synth", { ...p }),
  recordings: () => post("/api/recordings", {}),
  environments: () => post("/api/environments", {}),
  environment: (p) => post("/api/environment", { ...p }),
  mcStart: (scene, p) => post("/api/montecarlo/start", { scene, ...p }),
  job: (job_id) => post("/api/job", { job_id }),
  jobCancel: (job_id) => post("/api/job/cancel", { job_id }),
  save: (name, scene, params, notes) => post("/api/experiment/save", { name, scene, params, notes }),
  listExperiments: () => get("/api/experiment/list"),
  load: (name) => post("/api/experiment/load", { name }),
};
