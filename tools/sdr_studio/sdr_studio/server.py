"""Stdlib HTTP server: JSON compute API + static frontend.

Zero third-party server dependencies (only NumPy/SciPy inside the engine). Compute
endpoints are synchronous and fast (geometry/propagation/beamforming are sub-ms to
a few ms; the localization landscape is a bounded grid of cheap evaluations). A
tiny background-job facility handles the one genuinely expensive task (Monte-Carlo
localization) with progress + cancellation.

Run: ``python -m sdr_studio`` (serves http://127.0.0.1:8777 by default).
"""
from __future__ import annotations

import json
import os
import threading
import uuid
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import numpy as np

from dataclasses import asdict

from .engine import (scene as S, geometry as geom, propagation as prop,
                     beamforming as bf, localization as loc, observability as obs,
                     waveform as wf, detection as det, presets, environment as envmod)

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.normpath(os.path.join(HERE, "..", "static"))
EXPERIMENTS_DIR = os.path.normpath(os.path.join(HERE, "..", "experiments"))
os.makedirs(EXPERIMENTS_DIR, exist_ok=True)

MIME = {".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript",
        ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml",
        ".png": "image/png", ".ico": "image/x-icon", ".map": "application/json"}

_JOBS: dict[str, dict] = {}


# --------------------------------------------------------------------------- #
# Endpoint implementations
# --------------------------------------------------------------------------- #
def _scene(body) -> S.Scene:
    return S.Scene.from_dict(body["scene"])


def _source_enu(sc: S.Scene, body):
    """Resolve a source either by index into the scene or by explicit az/el/range."""
    if "source_index" in body and body["source_index"] is not None:
        return np.array(sc.sources[int(body["source_index"])].position_enu(float(body.get("t", 0.0))))
    az = float(body.get("az_deg", 270)); el = float(body.get("el_deg", 5))
    r = float(body.get("range_m", 15000))
    return np.array(geom.unit_vector(az, el)) * r


def ep_presets(_):
    return {"presets": presets.list_presets()}


def ep_preset(body):
    return {"scene": presets.get_preset(body["key"]).to_dict()}


def ep_environments(_):
    """WS1: list the importable georeferenced 3D RF environments."""
    return {"environments": envmod.list_environments()}


def ep_environment(body):
    """WS1: return real-geodata reflectors (building facades + water) for an
    environment, ready to drop into the scene. Honest, bounded, offline."""
    refl = envmod.load_environment(
        body.get("key", "chicago_west_loop"),
        receiver_latlon=body.get("receiver"),
        max_buildings=int(body.get("max_buildings", 40)),
        max_range_m=float(body.get("max_range_m", 600.0)),
        max_reflectors=int(body.get("max_reflectors", 48)),
        with_roofs=bool(body.get("with_roofs", False)))
    walls = sum(1 for r in refl if r.kind == "finite_plane")
    water = sum(1 for r in refl if r.material and r.material.startswith("water"))
    return {"reflectors": [asdict(r) for r in refl],
            "summary": {"total": len(refl), "building_facades": walls, "water": water}}


def ep_geometry(body):
    return geom.summarize(_scene(body))


def ep_interchannel(body):
    sc = _scene(body); s = _source_enu(sc, body)
    level = int(body.get("level", 3))
    res = prop.inter_channel(sc, s, level=level)
    # include path primitives for the first antenna (for the ray/phasor view), with
    # each path's complex contribution at the carrier so the UI can draw the phasor sum
    paths = prop.paths_to_antenna(sc, geom.positions(sc)[0], s, level)
    f0 = sc.carrier_hz
    for p in paths:
        c = p["amp"] * np.exp(1j * p["phase0"]) * np.exp(-1j * 2 * np.pi * f0 * p["tau"])
        p["re"], p["im"] = float(c.real), float(c.imag)
        p.pop("phase0", None)
    res["paths"] = paths
    res["taps"] = prop.impulse_taps(sc, 0, s, level)
    return res


def ep_sky(body):
    """Azimuth sweep of inter-channel phase & amplitude at one antenna pair — the
    sky-direction-dependent signature + the induced localization bias."""
    sc = _scene(body); level = int(body.get("level", 3))
    el = float(body.get("el_deg", 5)); r = float(body.get("range_m", 15000))
    azs = np.linspace(0, 360, int(body.get("n_az", 181)))
    dphi, amp = [], []
    for az in azs:
        s = np.array(geom.unit_vector(az, el)) * r
        ic = prop.inter_channel(sc, s, level=level)
        ref = 1 if len(ic["dphi_deg"]) > 1 else 0
        dphi.append(ic["dphi_deg"][ref] if ic["dphi_deg"] else 0.0)
        amp.append(ic["amp_ratio_db"][ref] if ic["amp_ratio_db"] else 0.0)
    # bias vs the Level-1 (direct-only) reference
    dphi0 = []
    for az in azs:
        s = np.array(geom.unit_vector(az, el)) * r
        ic = prop.inter_channel(sc, s, level=1)
        ref = 1 if len(ic["dphi_deg"]) > 1 else 0
        dphi0.append(ic["dphi_deg"][ref] if ic["dphi_deg"] else 0.0)
    bias = [((a - b + 180) % 360) - 180 for a, b in zip(dphi, dphi0)]
    return {"az": azs.tolist(), "dphi_deg": dphi, "amp_ratio_db": amp,
            "phase_bias_deg": bias}


def ep_freqresp(body):
    sc = _scene(body); s = _source_enu(sc, body)
    level = int(body.get("level", 3)); ai = int(body.get("antenna_index", 0))
    bw = float(body.get("bandwidth_hz", sc.bandwidth_hz))
    f = sc.carrier_hz + np.linspace(-bw / 2, bw / 2, int(body.get("n_freq", 257)))
    H = prop.frequency_response(sc, ai, s, f, level)
    return {"freq_offset_hz": (f - sc.carrier_hz).tolist(),
            "mag_db": (20 * np.log10(np.abs(H) + 1e-18)).tolist(),
            "phase_deg": np.degrees(np.angle(H)).tolist()}


def ep_beam(body):
    sc = _scene(body)
    if body.get("array_factor"):
        # uniform-weight directivity of the array itself (no source needed)
        n = len(geom.positions(sc))
        w = np.ones(n, dtype=complex) / n
        a2, e2, p2 = bf.pattern_2d(sc, w)
        return {"az2": a2, "el2": e2, "pattern2_db": p2, "array_factor": True, "n_elements": n}
    method = body.get("method", "das")
    di = int(body.get("desired_idx", 0))
    inter = [int(x) for x in body.get("interferer_idx", [])]
    empirical = bool(body.get("empirical", False))
    level = int(body.get("level", 1))
    w = bf.weights(sc, method, di, inter, empirical=empirical, level=level)
    az, pdb = bf.pattern(sc, w, el_deg=float(body.get("el_deg", 5)))
    m = bf.metrics(sc, w, di, inter)
    out = {"az": az, "pattern_db": pdb, "metrics": m,
           "weights": [[float(x.real), float(x.imag)] for x in w]}
    if body.get("want_3d"):
        a2, e2, p2 = bf.pattern_2d(sc, w)
        out["az2"] = a2
        out["el2"] = e2
        out["pattern2_db"] = p2
    return out


def _build_sim(sc, body):
    ac = loc.draw_traffic(
        int(body.get("n_aircraft", 60)),
        az_lo=float(body.get("az_lo", 200)), az_hi=float(body.get("az_hi", 320)),
        el_lo=float(body.get("el_lo", 1)), el_hi=float(body.get("el_hi", 15)),
        range_km_lo=float(body.get("range_km_lo", 8)),
        range_km_hi=float(body.get("range_km_hi", 45)),
        seed=int(body.get("seed", sc.seed)))
    true = [float(body.get("true_E", 0)), float(body.get("true_N", 0)), 0.0]
    sim = loc.simulate(sc, ac, true,
                       phase_noise_deg=float(body.get("phase_noise_deg", 8)),
                       struct_amp_deg=float(body.get("struct_amp_deg", 0)),
                       struct_az_deg=float(body.get("struct_az_deg", 0)),
                       seed=int(body.get("seed", sc.seed)) + 1)
    return ac, true, sim


def ep_localize(body):
    sc = _scene(body)
    ac, true, sim = _build_sim(sc, body)
    est = loc.localize(sim, prior_half_m=float(body.get("prior_half_m", 400)))
    land = objective = None
    if body.get("landscape", True):
        land = loc.objective_landscape(sim, half_m=float(body.get("prior_half_m", 400)),
                                       n=int(body.get("grid_n", 41)))
    fish = loc.fisher(sim, [est["est_E"], est["est_N"], 0.0],
                      sigma_deg=float(body.get("phase_noise_deg", 8)))
    gauge = loc.gauge_demo(sim, [est["est_E"], est["est_N"], 0.0])
    # aircraft directions for the sky plot
    d = ac - np.array(true)
    az = (np.degrees(np.arctan2(d[:, 0], d[:, 1])) % 360).tolist()
    el = np.degrees(np.arcsin(d[:, 2] / np.linalg.norm(d, axis=1))).tolist()
    return {"true": true[:2], "est": [est["est_E"], est["est_N"]],
            "error_m": float(np.hypot(est["est_E"] - true[0], est["est_N"] - true[1])),
            "landscape": land, "fisher": fish, "gauge": gauge,
            "traffic_az": az, "traffic_el": el, "n_aircraft": len(ac)}


def ep_observability(body):
    sc = _scene(body)
    _, _, sim = _build_sim(sc, body)
    return obs.analyze(sim, sigma_deg=float(body.get("phase_noise_deg", 8)))


def ep_waveform(body):
    """Mode-S/ADS-B waveform + collision generation, correlation and CRC decode."""
    fs = float(body.get("fs_mhz", 8.0)) * 1e6
    noise_db = float(body.get("noise_db", -25.0))
    seed = int(body.get("seed", 0))
    srcs = body.get("sources") or [{"t0_us": 0.0, "amp_db": 0.0, "cfo_hz": 0.0, "seed": 1}]
    t_us, iq, used = wf.generate(fs, srcs, noise_db=noise_db, seed=seed)
    mag = np.abs(iq)
    corr = wf.preamble_corr(iq, fs)
    dec = wf.decode(iq, fs)
    biterr = None
    if dec.get("bits") and used:
        biterr = int(np.sum(np.array(dec["bits"]) != np.array(used[0]["bits"])))

    def thin(a, maxn=1800):
        a = np.asarray(a)
        return a if len(a) <= maxn else a[:: int(np.ceil(len(a) / maxn))]
    tc = (np.arange(len(corr)) / fs) * 1e6
    return {
        "t_us": [float(x) for x in thin(t_us)], "mag": [float(x) for x in thin(mag)],
        "corr_t_us": [float(x) for x in thin(tc)], "corr": [float(x) for x in thin(corr)],
        "decode": {k: v for k, v in dec.items() if k != "bits"},
        "biterr": biterr, "n_bits": wf.N_BITS, "n_sources": len(srcs),
        "fs_mhz": fs / 1e6, "truth": [{"t0_us": u["t0_us"]} for u in used],
    }


def ep_detection(body):
    """Carrier-assisted weak-signal detection ROC + Pd-vs-SNR."""
    args = (float(body.get("snr_db", -12)), float(body.get("int_time_us", 120)),
            float(body.get("fs_mhz", 2.4)) * 1e6, float(body.get("carrier_err_hz", 0)),
            int(body.get("n_channels", 2)), float(body.get("target_pfa", 1e-3)))
    r = det.analyze(*args)
    r["pd_vs_snr"] = det.pd_vs_snr(args[1], args[2], args[3], args[4], args[5])
    return r


def ep_recordings(body):
    """List decoded recordings in static/data (auto-discovered — drop a JSON in
    and it appears). Returns light metadata only, not the full tracks."""
    data_dir = os.path.join(STATIC_DIR, "data")
    out = []
    if os.path.isdir(data_dir):
        for fn in sorted(os.listdir(data_dir)):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(data_dir, fn)) as f:
                    d = json.load(f)
                if "aircraft" not in d or "receiver" not in d:
                    continue
                out.append({"file": fn, "name": d.get("name", fn[:-5]),
                            "title": d.get("title", d.get("name", fn[:-5])),
                            "n_aircraft": d.get("n_aircraft", len(d.get("aircraft", []))),
                            "n_heard": d.get("n_heard"), "duration_s": d.get("duration_s"),
                            "receiver": d.get("receiver")})
            except Exception:
                continue
    return {"recordings": out}


def ep_traffic(body):
    """Synthetic aircraft set (az/el/range + synthetic carrier offset & RSSI) for
    the Recording Explorer — no raw IQ, works without recordings."""
    n = int(body.get("n", 40)); seed = int(body.get("seed", 0))
    ac = loc.draw_traffic(n, az_lo=float(body.get("az_lo", 200)), az_hi=float(body.get("az_hi", 320)),
                          el_lo=float(body.get("el_lo", 1)), el_hi=float(body.get("el_hi", 15)),
                          range_km_lo=float(body.get("range_km_lo", 8)), range_km_hi=float(body.get("range_km_hi", 45)),
                          seed=seed)
    r = np.linalg.norm(ac, axis=1)
    az = np.degrees(np.arctan2(ac[:, 0], ac[:, 1])) % 360
    el = np.degrees(np.arcsin(np.clip(ac[:, 2] / np.maximum(r, 1e-9), -1, 1)))
    rng = np.random.default_rng(seed + 5)
    cfo = rng.normal(0, 25e3, n)
    rssi = -38 - 20 * np.log10(r / 1e3 + 1e-9) + rng.normal(0, 2, n)
    out = [{"id": f"AC{i + 1:02d}", "E": float(ac[i, 0]), "N": float(ac[i, 1]), "U": float(ac[i, 2]),
            "az": float(az[i]), "el": float(el[i]), "range_km": float(r[i] / 1e3),
            "cfo_khz": float(cfo[i] / 1e3), "rssi_db": float(rssi[i])} for i in range(n)]
    return {"aircraft": out, "n": n}


def ep_montecarlo_start(body):
    """Background Monte-Carlo localization error distribution (progress+cancel)."""
    jid = uuid.uuid4().hex[:12]
    _JOBS[jid] = {"status": "running", "progress": 0.0, "result": None, "cancel": False}
    sc = _scene(body)
    trials = int(body.get("trials", 100))

    def run():
        errs = []
        try:
            for t in range(trials):
                if _JOBS[jid]["cancel"]:
                    _JOBS[jid]["status"] = "cancelled"; return
                b = dict(body); b["seed"] = int(body.get("seed", 0)) + t * 7919
                ac, true, sim = _build_sim(sc, b)
                est = loc.localize(sim, prior_half_m=float(body.get("prior_half_m", 400)),
                                   n_grid=19, n_starts=3)
                errs.append(float(np.hypot(est["est_E"] - true[0], est["est_N"] - true[1])))
                _JOBS[jid]["progress"] = (t + 1) / trials
            arr = np.array(errs)
            _JOBS[jid].update(status="done", result={
                "errors_m": errs, "rmse_m": float(np.sqrt(np.mean(arr ** 2))),
                "median_m": float(np.median(arr)), "p95_m": float(np.percentile(arr, 95))})
        except Exception as e:  # noqa: BLE001
            _JOBS[jid].update(status="error", result={"error": str(e)})

    threading.Thread(target=run, daemon=True).start()
    return {"job_id": jid}


def ep_job(body):
    j = _JOBS.get(body["job_id"])
    if not j:
        return {"error": "unknown job"}
    return {"status": j["status"], "progress": j["progress"], "result": j["result"]}


def ep_job_cancel(body):
    j = _JOBS.get(body["job_id"])
    if j:
        j["cancel"] = True
    return {"ok": True}


def ep_save(body):
    name = "".join(c for c in body["name"] if c.isalnum() or c in "-_ ").strip() or "experiment"
    path = os.path.join(EXPERIMENTS_DIR, name + ".json")
    payload = {"scene": body["scene"], "notes": body.get("notes", ""),
               "saved_params": body.get("params", {})}
    with open(path, "w") as f:
        json.dump(payload, f, indent=2)
    return {"saved": name}


def ep_list_experiments(_):
    out = []
    for fn in sorted(os.listdir(EXPERIMENTS_DIR)):
        if fn.endswith(".json"):
            out.append(fn[:-5])
    return {"experiments": out}


def ep_load(body):
    path = os.path.join(EXPERIMENTS_DIR, os.path.basename(body["name"]) + ".json")
    with open(path) as f:
        return json.load(f)


ROUTES = {
    "/api/presets": ep_presets, "/api/preset": ep_preset,
    "/api/geometry": ep_geometry, "/api/propagation/interchannel": ep_interchannel,
    "/api/propagation/sky": ep_sky, "/api/propagation/freqresp": ep_freqresp,
    "/api/beamforming/pattern": ep_beam, "/api/localization/run": ep_localize,
    "/api/observability/analyze": ep_observability,
    "/api/waveform/generate": ep_waveform, "/api/detection/roc": ep_detection,
    "/api/traffic/synth": ep_traffic, "/api/recordings": ep_recordings,
    "/api/environments": ep_environments, "/api/environment": ep_environment,
    "/api/montecarlo/start": ep_montecarlo_start, "/api/job": ep_job,
    "/api/job/cancel": ep_job_cancel, "/api/experiment/save": ep_save,
    "/api/experiment/list": ep_list_experiments, "/api/experiment/load": ep_load,
}


# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def _send(self, code, body_bytes, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body_bytes)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body_bytes)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", ""):
            path = "/index.html"
        if path == "/api/presets":
            return self._json(ep_presets({}))
        if path == "/api/experiment/list":
            return self._json(ep_list_experiments({}))
        # static
        safe = os.path.normpath(os.path.join(STATIC_DIR, path.lstrip("/")))
        if not safe.startswith(STATIC_DIR) or not os.path.isfile(safe):
            return self._send(404, b'{"error":"not found"}')
        ext = os.path.splitext(safe)[1]
        with open(safe, "rb") as f:
            self._send(200, f.read(), MIME.get(ext, "application/octet-stream"))

    def do_POST(self):
        path = urlparse(self.path).path
        fn = ROUTES.get(path)
        if not fn:
            return self._send(404, b'{"error":"unknown endpoint"}')
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            self._json(fn(body))
        except Exception as e:  # noqa: BLE001
            self._json({"error": f"{type(e).__name__}: {e}",
                        "trace": traceback.format_exc()}, code=500)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode("utf-8"))


def serve(host="127.0.0.1", port=8777):
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}"
    print(f"SDR Research Studio  →  {url}")
    print("(Ctrl-C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped.")
        httpd.shutdown()
