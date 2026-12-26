#!/usr/bin/env python3
"""Is the ~80 deg inter-channel phase floor STRUCTURED by sky direction (a
calibratable multipath/antenna-pattern bias) or irreducible noise?

Map the post-self-cal residual over (az, el); then CROSS-VALIDATE: build the
directional correction on a training set of aircraft, apply it to a disjoint test
set, and see whether the held-out residual actually drops. A real, calibratable
structure would beat the floor with NO new hardware; noise would not survive the
holdout.
"""
import json, math
import numpy as np

SP = "scratch"
TRUE = (41.88279, -87.64671, 276.0)
LAM = 299792458.0 / 1090e6
K = 2 * math.pi * 3.30 / LAM
COSL = math.cos(math.radians(TRUE[0]))
def azel(lat, lon, alt_ft):
    e = (lon - TRUE[1]) * 111320.0 * COSL; n = (lat - TRUE[0]) * 110540.0
    u = alt_ft * 0.3048 - TRUE[2]; g = math.hypot(e, n)
    return (math.degrees(math.atan2(e, n)) % 360), math.degrees(math.atan2(u, g))
def wrap(a): return (a + math.pi) % (2 * math.pi) - math.pi

def load(rec):
    SC = json.load(open(f"{SP}/selfcal.json"))[rec]
    psi = math.radians(SC["baseline_az_deg"]); off = math.radians(SC["offset_deg"])
    F = [r for r in json.load(open(f"{SP}/features.json")) if r["rec"] == rec and r.get("coh", 1) >= 0.4]
    rows = []
    for r in F:
        az, el = azel(r["lat"], r["lon"], r["alt"])
        pred = K * math.cos(math.radians(el)) * math.cos(math.radians(az) - psi) + off
        rows.append((r["ic"], az, el, wrap(r["dphi"] - pred), r["coh"]))
    return rows

AZB = np.arange(0, 361, 20.0); ELB = np.arange(0, 31, 5.0)   # 18 x 6 bins
def binidx(az, el):
    ia = min(int(az // 20), len(AZB) - 2); ie = min(int(el // 5), len(ELB) - 2)
    return ia, ie
def cmean(a):                       # circular mean of angles (rad)
    return math.atan2(np.mean(np.sin(a)), np.mean(np.cos(a))) if len(a) else 0.0
def crms(a): return math.degrees(math.sqrt(np.mean(np.array(a) ** 2)))

def build_map(rows):
    acc = {}
    for ic, az, el, res, co in rows:
        acc.setdefault(binidx(az, el), []).append(res)
    return {k: cmean(np.array(v)) for k, v in acc.items() if len(v) >= 4}

def run(rec):
    rows = load(rec)
    acs = sorted({r[0] for r in rows})
    rng = np.random.default_rng(1); rng.shuffle(acs)
    half = set(acs[:len(acs) // 2])
    train = [r for r in rows if r[0] in half]; test = [r for r in rows if r[0] not in half]
    cmap = build_map(train)
    before = [r[3] for r in test]
    after = [wrap(r[3] - cmap.get(binidx(r[1], r[2]), 0.0)) for r in test]
    rb, ra = crms(before), crms(after)
    # full-data map for the figure
    full = build_map(rows)
    print(f"{rec}: held-out residual  before {rb:.1f} deg  ->  after directional cal {ra:.1f} deg "
          f"({100*(rb-ra)/rb:+.0f}%)  [{len(acs)} aircraft, {len(rows)} msgs]")
    return dict(rec=rec, before=round(rb, 1), after=round(ra, 1),
                improve_pct=round(100 * (rb - ra) / rb, 0), full=full,
                n_ac=len(acs), n=len(rows))

out = {}
for rec in ("dec14", "dec8"):
    out[rec] = run(rec)

# figure: sky-map of the directional bias (dec14) + before/after
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"figure.facecolor": "#0c1218", "axes.facecolor": "#0f1620",
    "axes.edgecolor": "#2d4053", "text.color": "#dbe6f0", "axes.labelcolor": "#9fb2c4",
    "xtick.color": "#9fb2c4", "ytick.color": "#9fb2c4"})
fig, axs = plt.subplots(1, 2, figsize=(15, 6))
d = out["dec14"]; Z = np.full((len(ELB) - 1, len(AZB) - 1), np.nan)
for (ia, ie), v in d["full"].items(): Z[ie, ia] = math.degrees(v)
im = axs[0].imshow(Z, origin="lower", aspect="auto", cmap="RdBu", vmin=-120, vmax=120,
                   extent=[0, 360, 0, 30])
axs[0].set_xlabel("azimuth (deg)"); axs[0].set_ylabel("elevation (deg)")
axs[0].set_title("dec14: mean phase residual by sky direction (the structure in the floor)")
cb = fig.colorbar(im, ax=axs[0], fraction=0.046); cb.set_label("mean residual (deg)", color="#9fb2c4"); cb.ax.tick_params(colors="#9fb2c4")
labels = list(out); xb = np.arange(len(labels))
axs[1].bar(xb - 0.18, [out[k]["before"] for k in labels], 0.36, color="#ef6f6f", label="floor (self-cal only)")
axs[1].bar(xb + 0.18, [out[k]["after"] for k in labels], 0.36, color="#5fd38a", label="+ directional cal (held out)")
axs[1].set_xticks(xb); axs[1].set_xticklabels(labels); axs[1].set_ylabel("held-out residual RMS (deg)")
axs[1].set_title("Does a direction map beat the floor on held-out aircraft?"); axs[1].legend(facecolor="#0f1620", labelcolor="#9fb2c4")
axs[1].grid(color="#1b2836", lw=0.4, axis="y")
fig.suptitle("Calibration sky-map: structure in the inter-channel phase floor (cross-validated)", color="#dbe6f0", fontsize=13)
fig.tight_layout(rect=[0, 0, 1, 0.95])
fig.savefig("wow/calmap.png", dpi=130, facecolor="#0c1218")

# export for lab (dec14 map as a grid + numbers)
grid = [[(round(math.degrees(out["dec14"]["full"][(ia, ie)]), 1)
          if (ia, ie) in out["dec14"]["full"] else None)
         for ia in range(len(AZB) - 1)] for ie in range(len(ELB) - 1)]
json.dump({"az_edges": AZB.tolist(), "el_edges": ELB.tolist(), "grid": grid,
           "dec14": {k: out["dec14"][k] for k in ("before", "after", "improve_pct", "n_ac", "n")},
           "dec8": {k: out["dec8"][k] for k in ("before", "after", "improve_pct", "n_ac", "n")}},
          open("static/data/calmap.json", "w"))
print("figure -> wow/calmap.png ; data -> static/data/calmap.json")
