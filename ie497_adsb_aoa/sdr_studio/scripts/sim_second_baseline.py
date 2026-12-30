#!/usr/bin/env python3
"""How much would a second, non-coplanar baseline tighten receiver localization?

Fisher-information / CRLB on the REAL dec14 traffic geometry. For each aircraft
message, a baseline b measures phase phi = (2pi/lambda) b . u_hat, with
  d phi / dR_j = -(2pi/lambda)/r * ( b_j - (b.u) u_j )   (j = E, N).
F = (1/sigma^2) sum rows rows^T  (2x2);  Cov = F^-1  ->  CRLB error ellipse.
This is the AMBIGUITY-RESOLVED lower bound: it shows the geometry's CONDITIONING
(ellipse shape / anisotropy), i.e. which axis is weak and how a second baseline
fills it in. Absolute values are best-case; the blind result is worse (12-lambda
ambiguity). The SHAPE is the point and it matches the observed E-W ridge.
"""
import json, math
import numpy as np

SP = "scratch"
TRUE = (41.88279, -87.64671, 276.0)
LAM = 299792458.0 / 1090e6
TWO_PI_L = 2 * math.pi / LAM
Blen = 3.30                          # baseline length (m)
SIG = math.radians(80.0)            # per-message phase noise (the measured floor)

F = [r for r in json.load(open(f"{SP}/features.json")) if r["rec"] == "dec14"]
lat0, lon0 = TRUE[0], TRUE[1]; COSL = math.cos(math.radians(lat0))
# LOS unit vectors from the receiver to each aircraft (array-design sim: R known)
U = []
for r in F:
    e = (r["lon"] - lon0) * 111320.0 * COSL
    n = (r["lat"] - lat0) * 110540.0
    u = r["alt"] * 0.3048 - TRUE[2]
    rr = math.sqrt(e * e + n * n + u * u)
    if rr > 100:
        U.append((e / rr, n / rr, u / rr))
U = np.array(U)                      # (N,3) unit LOS
rN = len(U)
# per-message range (for the 1/r factor)
rng = np.array([max(100.0, math.sqrt(((r["lon"]-lon0)*111320*COSL)**2 +
        ((r["lat"]-lat0)*110540)**2 + (r["alt"]*0.3048-TRUE[2])**2)) for r in F
        if math.sqrt(((r["lon"]-lon0)*111320*COSL)**2+((r["lat"]-lat0)*110540)**2+(r["alt"]*0.3048-TRUE[2])**2) > 100])

def baseline_vec(az_deg):
    a = math.radians(az_deg)
    return np.array([math.sin(a) * Blen, math.cos(a) * Blen, 0.0])   # horizontal, length Blen

def fisher(baselines):
    Fm = np.zeros((2, 2))
    for b in baselines:
        bu = U @ b                                   # (N,) b.u per message
        # d phi / dR_j = -(2pi/l)/r * (b_j - (b.u) u_j), j = E,N
        row_E = -TWO_PI_L / rng * (b[0] - bu * U[:, 0])
        row_N = -TWO_PI_L / rng * (b[1] - bu * U[:, 1])
        J = np.vstack([row_E, row_N]).T              # (N,2)
        Fm += (J.T @ J) / SIG**2
    return Fm

def ellipse(Fm):
    Cov = np.linalg.inv(Fm)
    w, v = np.linalg.eigh(Cov)                        # ascending
    smin, smaj = math.sqrt(max(w[0], 0)), math.sqrt(max(w[1], 0))
    sE, sN = math.sqrt(Cov[0, 0]), math.sqrt(Cov[1, 1])
    return dict(sE=sE, sN=sN, smaj=smaj, smin=smin, ratio=smaj / max(smin, 1e-9),
                ang=math.degrees(math.atan2(v[1, 1], v[0, 1])), Cov=Cov)

PSI = 164.0                                            # dec14 self-cal baseline azimuth
configs = {
    "1 baseline (current, az164)":        [baseline_vec(PSI)],
    "+ N-S second (az0)":                 [baseline_vec(PSI), baseline_vec(0)],
    "+ E-W second (az90)":                [baseline_vec(PSI), baseline_vec(90)],
    "+ perpendicular second (az254)":     [baseline_vec(PSI), baseline_vec(PSI + 90)],
}
print(f"dec14 geometry: {rN} LOS vectors, baseline {Blen} m, phase noise {math.degrees(SIG):.0f} deg")
res = {}
for name, bl in configs.items():
    el = ellipse(fisher(bl))
    res[name] = el
    print(f"  {name:34}: sigE {el['sE']:7.2f}  sigN {el['sN']:7.2f} m | "
          f"major {el['smaj']:7.2f}  minor {el['smin']:6.2f} m | elongation {el['ratio']:5.1f}x")

base = res["1 baseline (current, az164)"]
for name in list(configs)[1:]:
    imp = base["smaj"] / res[name]["smaj"]
    print(f"  weak-axis (major) tightening vs single: {name:34} -> {imp:5.1f}x")

# ---- figure: CRLB error ellipses (log-scaled radius so shapes are visible) ---
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"figure.facecolor": "#0c1218", "axes.facecolor": "#0f1620",
    "axes.edgecolor": "#2d4053", "text.color": "#dbe6f0", "axes.labelcolor": "#9fb2c4",
    "xtick.color": "#9fb2c4", "ytick.color": "#9fb2c4"})
fig, ax = plt.subplots(figsize=(9, 9))
cols = {"1 baseline (current, az164)": "#ef6f6f", "+ N-S second (az0)": "#4fd1c5",
        "+ E-W second (az90)": "#5aa9ff", "+ perpendicular second (az254)": "#5fd38a"}
th = np.linspace(0, 2 * np.pi, 200)
for name, el in res.items():
    Cov = el["Cov"]; w, v = np.linalg.eigh(Cov)
    # 1-sigma ellipse, radius log-compressed for visibility: r' = sign*log10(1+r)
    pts = (v @ (np.vstack([np.sqrt(max(w[0],0)) * np.cos(th), np.sqrt(max(w[1],0)) * np.sin(th)])))
    rad = np.hypot(pts[0], pts[1]); comp = np.log10(1 + rad) / np.maximum(rad, 1e-9)
    ax.plot(pts[0] * comp, pts[1] * comp, color=cols[name], lw=2.2,
            label=f"{name}  (elong {el['ratio']:.0f}x)")
ax.plot(0, 0, "*", color="#ffd166", ms=18, markeredgecolor="k", markeredgewidth=0.4)
ax.set_aspect("equal"); ax.grid(color="#1b2836", lw=0.4)
ax.set_xlabel("East  (log-compressed metres)"); ax.set_ylabel("North  (log-compressed metres)")
ax.set_title("CRLB error ellipse — a second baseline rounds out the weak (East) axis\n(dec14 geometry; ambiguity-resolved lower bound)")
ax.legend(loc="upper right", facecolor="#0f1620", edgecolor="#2d4053", labelcolor="#9fb2c4", fontsize=9)
fig.tight_layout()
fig.savefig("wow/second_baseline_crlb.png", dpi=130, facecolor="#0c1218")
json.dump({k: {kk: (round(vv, 3) if isinstance(vv, float) else None)
               for kk, vv in v.items() if kk != "Cov"} for k, v in res.items()},
          open(f"{SP}/second_baseline.json", "w"))
print("figure -> wow/second_baseline_crlb.png")
