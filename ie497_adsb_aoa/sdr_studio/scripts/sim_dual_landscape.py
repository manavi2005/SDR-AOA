#!/usr/bin/env python3
"""Second-baseline ridge-collapse on BOTH recordings. Exports the single-vs-dual
blind phase-match landscapes to static/data/second_baseline.json for the Studio's
live toggle, and saves a per-recording figure.

Baseline-1 = the REAL measured inter-channel phase (the array's true orientation).
Baseline-2 = a synthesized perpendicular baseline (true phase from true receiver +
80-deg noise) -- a what-if hardware simulation, clearly labelled.
"""
import json, math
import numpy as np

SP = "scratch"
REPO = "."
TRUE = (41.88279, -87.64671, 276.0)
LAM = 299792458.0 / 1090e6
K = 2 * math.pi * 3.30 / LAM
NOISE = math.radians(80.0)
SELF = json.load(open(f"{SP}/selfcal.json"))
PSI_GRID = np.radians(np.arange(0, 360, 6.0)); cosP, sinP = np.cos(PSI_GRID), np.sin(PSI_GRID)

def run(REC):
    rng = np.random.default_rng(7)
    F = [r for r in json.load(open(f"{SP}/features.json")) if r["rec"] == REC and r.get("coh", 1) >= 0.5]
    if len(F) > 2600:
        F = list(rng.choice(F, 2600, replace=False))
    lon = np.array([r["lon"] for r in F]); lat = np.array([r["lat"] for r in F])
    u = np.array([r["alt"] for r in F]) * 0.3048
    dphi1 = np.array([r["dphi"] for r in F])
    w = np.clip(np.array([r["coh"] for r in F]), 0, 1)
    COSL = math.cos(math.radians(TRUE[0]))
    e = (lon - TRUE[1]) * 111320.0 * COSL; n = (lat - TRUE[0]) * 110540.0
    RU = TRUE[2]
    # synth baseline-2 perpendicular to the measured one
    psi2 = math.radians(SELF[REC]["baseline_az_deg"] + 90.0)
    de = e; dn = n; du = u - RU
    r = np.hypot(np.hypot(de, dn), du); cel = np.hypot(de, dn) / r; az = np.arctan2(de, dn)
    dphi2 = K * cel * np.cos(az - psi2) + 1.1 + NOISE * rng.standard_normal(len(F))
    dphi2 = (dphi2 + math.pi) % (2 * math.pi) - math.pi

    def match(Re, Rn, dphi):
        dde = e - Re; ddn = n - Rn; ddu = u - RU
        rr = np.hypot(np.hypot(dde, ddn), ddu); cl = np.hypot(dde, ddn) / rr; a = np.arctan2(dde, ddn)
        gA = K * cl * np.cos(a); gB = K * cl * np.sin(a); best = -1
        for i in range(len(PSI_GRID)):
            g = gA * cosP[i] + gB * sinP[i]
            Rl = np.abs(np.sum(w * np.exp(1j * (dphi - g)))) / np.sum(w)
            if Rl > best: best = Rl
        return best
    gx = np.arange(-15000, 15001, 750); gy = np.arange(-15000, 15001, 750)
    Z1 = np.zeros((len(gy), len(gx))); Z2 = np.zeros((len(gy), len(gx)))
    for iy, Rn in enumerate(gy):
        for ix, Re in enumerate(gx):
            m1 = match(Re, Rn, dphi1); Z1[iy, ix] = m1; Z2[iy, ix] = m1 * match(Re, Rn, dphi2)
    def widths(Z):
        iN = int(np.argmin(np.abs(gy))); iE = int(np.argmin(np.abs(gx))); thr = 0.9 * Z.max()
        return (round(np.sum(Z[iN, :] > thr) * (gx[1]-gx[0]) / 1000.0, 1),
                round(np.sum(Z[:, iE] > thr) * (gy[1]-gy[0]) / 1000.0, 1))
    e1, n1 = widths(Z1); e2, n2 = widths(Z2)
    print(f"{REC}: single East {e1} N {n1} km  ->  dual East {e2} N {n2} km  (East x{e1/max(e2,0.75):.1f})")
    norm = lambda Z: (Z / Z.max())
    return dict(gx_km=[round(x/1000, 2) for x in gx], gy_km=[round(y/1000, 2) for y in gy],
                Z1=[[round(float(v), 3) for v in row] for row in norm(Z1)],
                Z2=[[round(float(v), 3) for v in row] for row in norm(Z2)],
                single_E=e1, single_N=n1, dual_E=e2, dual_N=n2,
                tighten=round(e1/max(e2, 0.75), 1), n=len(F), psi2_deg=round(math.degrees(psi2), 0))

out = {rec: run(rec) for rec in ("dec14", "dec8")}
json.dump(out, open(f"{REPO}/static/data/second_baseline.json", "w"))
sz = __import__("os").path.getsize(f"{REPO}/static/data/second_baseline.json") // 1024
print(f"wrote static/data/second_baseline.json ({sz} KB)")

# figures (per recording, single vs dual)
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"figure.facecolor": "#0c1218", "axes.facecolor": "#0f1620",
    "axes.edgecolor": "#2d4053", "text.color": "#dbe6f0", "axes.labelcolor": "#9fb2c4",
    "xtick.color": "#9fb2c4", "ytick.color": "#9fb2c4"})
for rec, d in out.items():
    fig, axs = plt.subplots(1, 2, figsize=(14, 6.6))
    ext = [d["gx_km"][0], d["gx_km"][-1], d["gy_km"][0], d["gy_km"][-1]]
    for ax, Zk, t in [(axs[0], "Z1", f"1 baseline — East {d['single_E']} km"),
                      (axs[1], "Z2", f"+ perpendicular 2nd — East {d['dual_E']} km")]:
        ax.imshow(np.array(d[Zk]), origin="lower", extent=ext, aspect="equal", cmap="viridis", vmin=0, vmax=1)
        ax.plot(0, 0, "*", color="#ef6f6f", ms=20, markeredgecolor="k", markeredgewidth=0.5)
        ax.set_xlabel("East error (km)"); ax.set_ylabel("North error (km)"); ax.set_title(t)
    fig.suptitle(f"{rec}: a perpendicular 2nd baseline sharpens the blind receiver fix (2nd baseline simulated)",
                 color="#dbe6f0", fontsize=13)
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(f"{REPO}/wow/second_baseline_ridge_{rec}.png", dpi=130, facecolor="#0c1218")
    print(f"figure -> wow/second_baseline_ridge_{rec}.png")
