#!/usr/bin/env python3
"""Publication figure for the INDEPENDENT observability re-check (hyp C4)."""
import os, sys, math, json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exp_OBSVERIFY as E  # reuse the independent primitives

TLA, TLO, TAL = E.TLA, E.TLO, E.TAL

plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": 0.3,
                     "figure.dpi": 130, "savefig.dpi": 160})
fig = plt.figure(figsize=(14, 8.2))
gs = fig.add_gridspec(2, 3, hspace=0.42, wspace=0.30, top=0.90)

col = {"dec8": "#1f77b4", "dec14": "#d62728"}

# ---- gather data
dat = {}
for rec in ("dec8", "dec14"):
    d = E.load(rec); fb = E.fim(d, "acbal")
    az, el = E.my_azel(TLA, TLO, TAL, d["lat"], d["lon"], d["alt"])
    essw = E.ess_participation(fb["J"], fb["w"], d["ic"], fb["vec"][:, 0])
    esss = E.ess_participation(fb["J"], fb["w"], d["ic"], fb["vec"][:, 1])
    g = E.K * np.cos(el) * np.cos(az - math.radians(fb["psi"]))
    rho = E.icc_scalar(g, d["ic"], fb["w"])
    sig = E.residual_sigma(d, fb)
    dat[rec] = dict(d=d, fb=fb, az=np.degrees(az) % 360, essw=essw, esss=esss, icc=rho,
                    nac=len(np.unique(d["ic"])), sig=sig)

# ===== Panel A: FIM position error ellipses (covariance = inv(Fpos)) =====
axA = fig.add_subplot(gs[0, 0])
for rec in ("dec8", "dec14"):
    fb = dat[rec]["fb"]
    cov = np.linalg.inv(fb["Fpos"])
    val, vec = np.linalg.eigh(cov)
    ang = math.degrees(math.atan2(vec[1, 1], vec[0, 1]))
    # scale ellipses to comparable size (normalise by strong-axis sigma)
    sc = 1.0 / math.sqrt(np.linalg.eigvalsh(fb["Fpos"])[1])
    w_, h_ = 2 * np.sqrt(val) / sc
    e = Ellipse((0, 0), w_, h_, angle=ang, fill=False, lw=2.2, color=col[rec],
                label=f"{rec}  kappa={fb['kappa']:.1f}")
    axA.add_patch(e)
    # near-null (weak) eigenvector arrow of Fpos  (direction of LEAST information)
    emin = fb["vec"][:, 0]
    axA.annotate("", xy=(emin[0] * 1.3 * math.sqrt(fb['kappa']), emin[1] * 1.3 * math.sqrt(fb['kappa'])),
                 xytext=(0, 0), arrowprops=dict(arrowstyle="->", color=col[rec], lw=1.4, alpha=0.7))
# WSW traffic direction (az~267)
axA.annotate("WSW traffic\n(range axis)", xy=(math.sin(math.radians(267)) * 2, math.cos(math.radians(267)) * 2),
             xytext=(-3.1, -1.3), fontsize=8, color="gray",
             arrowprops=dict(arrowstyle="->", color="gray", lw=1.1))
axA.set_xlim(-3.6, 3.6); axA.set_ylim(-3.6, 3.6); axA.set_aspect("equal")
axA.set_xlabel("East (normalised)"); axA.set_ylabel("North (normalised)")
axA.set_title("(A) FIM position error ellipse\nmild anisotropy; weak axis -> range", fontsize=9)
axA.legend(fontsize=7.5, loc="upper right")

# ===== Panel B: per-aircraft azimuth (polar) single-sector geometry =====
axB = fig.add_subplot(gs[0, 1], projection="polar")
axB.set_theta_zero_location("N"); axB.set_theta_direction(-1)
for rec in ("dec8", "dec14"):
    az = dat[rec]["az"]
    hist, edges = np.histogram(np.radians(az), bins=np.linspace(0, 2 * math.pi, 25))
    centers = (edges[:-1] + edges[1:]) / 2
    axB.bar(centers, hist, width=(edges[1] - edges[0]) * 0.9, alpha=0.5, color=col[rec], label=rec)
axB.set_title("(B) Message azimuth: single-sector WSW\n(+sparse NE tail)", fontsize=9, pad=16)
axB.legend(fontsize=7.5, loc="upper right", bbox_to_anchor=(1.15, 1.1))

# ===== Panel C: ESS collapse ladder =====
axC = fig.add_subplot(gs[0, 2])
labels = ["N msgs", "cluster-ESS\n(ICC)", "weak-axis\nlooks"]
x = np.arange(3); wbar = 0.36
for i, rec in enumerate(("dec8", "dec14")):
    d = dat[rec]["d"]; n = d["n"]; mbar = n / dat[rec]["nac"]
    deff = 1 + (mbar - 1) * dat[rec]["icc"]; clus = n / deff
    vals = [n, clus, dat[rec]["essw"]]
    axC.bar(x + (i - 0.5) * wbar, vals, wbar, color=col[rec], alpha=0.8, label=rec)
    for xi, v in zip(x + (i - 0.5) * wbar, vals):
        axC.text(xi, v * 1.4, f"{v:.0f}", ha="center", fontsize=7.5, color=col[rec])
axC.set_yscale("log"); axC.set_xticks(x); axC.set_xticklabels(labels, fontsize=8)
axC.set_ylabel("effective count (log)"); axC.set_ylim(3, 1e5)
axC.set_title("(C) ESS collapse: 25k msgs -> ~13 looks\n(within-track ICC + directional)", fontsize=9)
axC.legend(fontsize=7.5)

# ===== Panel D: kappa vs weak-axis ESS, real + synthetic + adversarial =====
axD = fig.add_subplot(gs[1, 0])
pts = []
for kind, mk in [("multi", "o"), ("single", "s"), ("two", "^")]:
    sd = E.synth(kind); sfb = E.fim(sd, "acbal")
    essw = E.ess_participation(sfb["J"], sfb["w"], sd["ic"], sfb["vec"][:, 0])
    axD.scatter(essw, sfb["kappa"], s=90, marker=mk, color="#2ca02c", edgecolor="k", zorder=3,
                label=f"synth {kind}")
for rec in ("dec8", "dec14"):
    axD.scatter(dat[rec]["essw"], dat[rec]["fb"]["kappa"], s=140, marker="*", color=col[rec],
                edgecolor="k", zorder=4, label=f"REAL {rec}")
axD.axhline(1.0, ls=":", color="gray"); axD.text(50, 1.05, "isotropic (kappa=1)", fontsize=7, color="gray")
axD.set_xlabel("weak-axis effective looks (ESS)"); axD.set_ylabel("condition number kappa")
axD.set_title("(D) Conditioning vs directional diversity\nmulti-sector recovers; single stays mild", fontsize=9)
axD.legend(fontsize=7, loc="upper right")

# ===== Panel E: adversarial kappa robustness (weighting / sector / profiling / LOO) =====
axE = fig.add_subplot(gs[1, 1])
d8 = E.load("dec8")
bars = {}
bars["unit"] = E.fim(d8, "unit")["kappa"]
bars["coh"] = E.fim(d8, "coh")["kappa"]
bars["acbal"] = E.fim(d8, "acbal")["kappa"]
dw = E.load("dec8", azlo=180, azhi=330); bars["WSW\nonly"] = E.fim(dw, "acbal")["kappa"]
w = E.wts(d8["coh"], d8["ic"], "acbal"); psi = E.gauge_psi(d8, w)
J = E.jac_fd(d8, psi); F = (J * w[:, None]).T @ J
v = np.linalg.eigvalsh(F[:2, :2]); bars["psi not\nprofiled"] = v[1] / v[0]
names = list(bars.keys()); vals = [bars[k] for k in names]
axE.bar(range(len(names)), vals, color="#1f77b4", alpha=0.8)
for i, vv in enumerate(vals):
    axE.text(i, vv + 0.08, f"{vv:.2f}", ha="center", fontsize=8)
axE.axhline(10, ls="--", color="red", alpha=0.6); axE.text(0.1, 10.3, "catastrophic (kappa=10) threshold", fontsize=7, color="red")
axE.set_xticks(range(len(names))); axE.set_xticklabels(names, fontsize=7.5)
axE.set_ylabel("dec8 kappa (pos block)"); axE.set_ylim(0, 12)
axE.set_title("(E) ADVERSARIAL: kappa stays mild under\nweighting / sector-cut / no-profiling", fontsize=9)

# ===== Panel F: budget vs empirical =====
axF = fig.add_subplot(gs[1, 2])
cats = ["naive\n(sqrt N)", "budget\nell*s/sqrt(ESS)", "beamwidth\nell_weak", "empirical\n(VERIFIED)"]
d8f = dat["dec8"]["fb"]; sig8 = dat["dec8"]["sig"]
naive = d8f["ml_weak"] * sig8 / math.sqrt(dat["dec8"]["d"]["n"]) * 1000
budget = d8f["ml_weak"] * sig8 / math.sqrt(dat["dec8"]["essw"]) * 1000
beam = d8f["ml_weak"] * 1000
vals = [naive, budget, beam, 820]  # empirical ~0.74-0.91 km -> 820 m midpoint
cols = ["#999999", "#1f77b4", "#1f77b4", "#2ca02c"]
axF.bar(range(4), vals, color=cols, alpha=0.85)
axF.axhspan(740, 910, color="#2ca02c", alpha=0.15)
for i, vv in enumerate(vals):
    axF.text(i, vv * 1.25, f"{vv:.0f} m", ha="center", fontsize=8)
axF.set_yscale("log"); axF.set_ylim(5, 3000)
axF.set_xticks(range(4)); axF.set_xticklabels(cats, fontsize=7.5)
axF.set_ylabel("dec8 weak-axis error (m, log)")
axF.set_title("(F) Budget brackets empirical within ~2x\n(naive sqrt-N over-claims by ~75x)", fontsize=9)

fig.suptitle("INDEPENDENT re-check (hyp C4): 2-channel receiver inverse is MILDLY conditioned "
             "(kappa 2.6/8.7) -- km error is an ESS+beamwidth budget, not a wall",
             fontsize=11, y=0.975)
out = os.path.join(HERE, "fig_OBSVERIFY.png")
fig.savefig(out, bbox_inches="tight")
print("[saved]", out)
