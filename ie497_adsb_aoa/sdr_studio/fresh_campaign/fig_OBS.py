#!/usr/bin/env python3
"""Publication figure for TRACK OBS -- the observability budget.
Reads obs_summary.json (scalars from exp_OBS.py) and recomputes light geometry from features.
Repro:  cd tools/sdr_studio/fresh_campaign && python3 exp_OBS.py && python3 fig_OBS.py
"""
import os, sys, math, json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exp_OBS as E  # noqa: E402

S = json.load(open(os.path.join(HERE, "obs_summary.json")))
d8 = E.load("dec8"); d14 = E.load("dec14")
fb8 = E.fim_budget(d8, "acbal"); fb14 = E.fim_budget(d14, "acbal")

plt.rcParams.update({"font.size": 9, "axes.titlesize": 10, "axes.titleweight": "bold",
                     "figure.dpi": 140, "savefig.dpi": 160})
C8, C14, CS = "#1f6feb", "#d1495b", "#2a9d8f"
fig = plt.figure(figsize=(14, 9.0))
gs = fig.add_gridspec(2, 3, hspace=0.42, wspace=0.34, left=0.055, right=0.975, top=0.86, bottom=0.085)

# ---- (A) single-sector geometry (polar az) + near-null axis -----------------
axA = fig.add_subplot(gs[0, 0], projection="polar")
axA.set_theta_zero_location("N"); axA.set_theta_direction(-1)
for d, c, lab in [(d8, C8, "dec8"), (d14, C14, "dec14")]:
    azr, _ = E.V.az_el_from(E.TLA, E.TLO, E.TAL, d["lat"], d["lon"], d["alt"])
    h, edges = np.histogram(np.mod(azr, 2 * np.pi), bins=72, range=(0, 2 * np.pi))
    ctr = 0.5 * (edges[:-1] + edges[1:])
    axA.plot(np.r_[ctr, ctr[0]], np.r_[h, h[0]], color=c, lw=1.6, label=lab)
for rec, c in [("dec8", C8), ("dec14", C14)]:
    b = math.radians(S[rec]["bearing"])
    axA.plot([b, b + math.pi], [axA.get_ylim()[1]] * 2, "--", color=c, lw=1.4, alpha=0.9)
axA.set_title("A  Single-sector traffic (WSW)\n+ FIM weak axis (dashed)", pad=26)
axA.legend(loc="lower left", bbox_to_anchor=(-0.18, -0.13), fontsize=8, frameon=False)
axA.text(math.radians(90), axA.get_ylim()[1] * 1.02, "E", ha="center", fontsize=8, color="0.4")

# ---- (B) observability-budget waterfall (ESS collapse) ----------------------
axB = fig.add_subplot(gs[0, 1])
for i, (rec, c) in enumerate([("dec8", C8), ("dec14", C14)]):
    e = S[rec]["ess"]
    stages = [("messages\nN", e["n"]), ("aircraft\ncluster-ESS", e["ess_cluster"]),
              ("indep looks\n(weak axis)", e["ess_weak"])]
    xs = np.arange(len(stages)) + (i - 0.5) * 0.18
    vals = [v for _, v in stages]
    axB.bar(xs, vals, width=0.16, color=c, label=rec, zorder=3)
    for x, v in zip(xs, vals):
        axB.text(x, v * 1.35, f"{v:.0f}" if v >= 10 else f"{v:.1f}", ha="center", fontsize=7.5, color=c, fontweight="bold")
axB.set_yscale("log"); axB.set_ylim(1, 1e5)
axB.set_xticks(range(3)); axB.set_xticklabels([s for s, _ in stages], fontsize=8)
axB.set_ylabel("effective count (log)")
axB.set_title("B  ESS collapse: 25k msgs -> ~13 looks\n(within-track + single-sector)")
axB.legend(frameon=False, fontsize=8); axB.grid(axis="y", alpha=0.25)

# ---- (C) CRLB error ellipses at truth (E-N plane) ---------------------------
axC = fig.add_subplot(gs[0, 2])
for d, fb, rec, c in [(d8, fb8, "dec8", C8), (d14, fb14, "dec14", C14)]:
    val, vec = np.linalg.eigh(fb["Fpos"])
    sig = math.radians(S[rec]["res_std_deg"])
    looks = S[rec]["ess"]["ess_weak"], S[rec]["ess"]["ess_strong"]
    # semi-axes (km) = sigma / sqrt(ESS_axis * lambda_axis)
    a_weak = sig / math.sqrt(max(looks[0] * val[0], 1e-12)) / 1000
    a_str = sig / math.sqrt(max(looks[1] * val[1], 1e-12)) / 1000
    ang = math.degrees(math.atan2(vec[1, 0], vec[0, 0]))   # weak eigvec, x=E y=N -> angle from E
    el = Ellipse((0, 0), 2 * a_weak, 2 * a_str, angle=ang, fill=False, edgecolor=c, lw=2, label=f"{rec}  kappa={S[rec]['kappa']:.1f}")
    axC.add_patch(el)
th = np.linspace(0, 2 * np.pi, 100)
axC.plot(0.82 * np.cos(th), 0.82 * np.sin(th), ":", color="0.5", lw=1.3, label="empirical 0.82 km")
axC.axhline(0, color="0.8", lw=0.6); axC.axvline(0, color="0.8", lw=0.6)
axC.set_xlim(-1.4, 1.4); axC.set_ylim(-1.4, 1.4); axC.set_aspect("equal")
axC.set_xlabel("East (km)"); axC.set_ylabel("North (km)")
axC.set_title("C  CRLB error ellipse at truth\nweak axis ~ E-W / range")
axC.legend(frameon=False, fontsize=7.5, loc="upper right")

# ---- (D) the metric behaves: looks vs kappa, real + synthetic ---------------
axD = fig.add_subplot(gs[1, 0])
pts = [("dec8", S["dec8"]["ess"]["ess_weak"], S["dec8"]["kappa"], C8, "o"),
       ("dec14", S["dec14"]["ess"]["ess_weak"], S["dec14"]["kappa"], C14, "o"),
       ("synth single", S["synth"]["single"]["ess_weak"], S["synth"]["single"]["kappa"], "0.45", "s"),
       ("synth two", S["synth"]["two"]["ess_weak"], S["synth"]["two"]["kappa"], "#e9c46a", "^"),
       ("synth multi", S["synth"]["multi"]["ess_weak"], S["synth"]["multi"]["kappa"], CS, "D")]
for lab, x, y, c, m in pts:
    axD.scatter(x, y, s=95, color=c, marker=m, zorder=3, edgecolor="k", lw=0.5)
    axD.annotate(lab, (x, y), textcoords="offset points", xytext=(7, 5), fontsize=7.5)
axD.annotate("", xy=(S["synth"]["multi"]["ess_weak"], S["synth"]["multi"]["kappa"]),
             xytext=(S["synth"]["single"]["ess_weak"], S["synth"]["single"]["kappa"]),
             arrowprops=dict(arrowstyle="->", color="0.6", lw=1.3, ls="--"))
axD.text(30, 1.9, "azimuth diversity\n-> observability recovers", fontsize=7.5, color="0.4")
axD.set_xlabel("weak-axis independent looks"); axD.set_ylabel("condition number kappa")
axD.set_title("D  Positive control: the metric behaves\n(more sectors -> more looks, kappa->1)")
axD.grid(alpha=0.25)

# ---- (E) high-elevation tail: the within-session lever ----------------------
axE = fig.add_subplot(gs[1, 1])
rows = []
for tag, lo, hi in [("all el", -2, 90), ("el<15", -2, 15), ("el>20", 20, 90), ("el>40", 40, 90)]:
    dd = E.load("dec8", elmin=lo, elmax=hi)
    if dd["n"] < 20:
        rows.append((tag, None)); continue
    ff = E.fim_budget(dd, "acbal")
    rows.append((tag, ff["ml_best"] * 1000))
tags = [r[0] for r in rows]; vals = [r[1] if r[1] else 0 for r in rows]
bars = axE.bar(tags, vals, color=[C8, "#9ec5fe", "#f4a261", "#e76f51"], zorder=3)
for b, v in zip(bars, vals):
    axE.text(b.get_x() + b.get_width() / 2, v + 15, f"{v:.0f} m", ha="center", fontsize=8, fontweight="bold")
axE.set_ylabel("strong-axis beamwidth (m)")
axE.set_title("E  High-elevation tail sharpens\nthe strong axis (not the range null)")
axE.grid(axis="y", alpha=0.25)

# ---- (F) the budget identity ------------------------------------------------
axF = fig.add_subplot(gs[1, 2]); axF.axis("off")
txt = (
    r"$\bf{Observability\ budget}$" "\n\n"
    r"error $\approx \dfrac{\mathrm{beamwidth}\times\sigma}{\sqrt{\mathrm{looks}}}$" "\n\n"
    f"dec8:  beamwidth 0.99 km,  $\\sigma$={S['dec8']['res_std_deg']:.0f}$\\degree$\n"
    f"   naive (looks=N=25214) : {S['dec8']['err_naive_m']:.0f} m\n"
    f"   honest (looks={S['dec8']['ess']['ess_weak']:.0f})      : {S['dec8']['err_pred_km']:.2f} km\n"
    f"   empirical (VERIFIED)  : 0.74-0.91 km\n\n"
    f"$\\kappa$ = {S['dec8']['kappa']:.1f} (dec8), {S['dec14']['kappa']:.1f} (dec14)\n"
    "  -> NOT catastrophically ill-conditioned\n\n"
    "weak axis -> E-W / range to WSW traffic\n"
    f"  dec8 {S['dec8']['bearing']:.0f}$\\degree$, dec14 {S['dec14']['bearing']:.0f}$\\degree$ from N\n\n"
    r"$\bf{Verdict}$: km scale is a conditioning/" "\n"
    "ESS fact of single-sector geometry,\n"
    "reproducible across sessions -- NOT a\n"
    "fundamental impossibility.\n"
    "Phase-shuffle leaves $\\kappa$ unchanged\n"
    "(geometry-only, cannot be gamed)."
)
axF.text(0.0, 0.98, txt, va="top", ha="left", fontsize=8.6, family="monospace",
         bbox=dict(boxstyle="round", fc="#f6f8fa", ec="0.7"))

fig.suptitle("Why the ADS-B 2-channel receiver inverse is ill-posed: an observability budget "
             "(km error = geometry + ESS, not impossibility)", fontsize=12, fontweight="bold", y=0.995)
out = os.path.join(HERE, "fig_OBS.png")
fig.savefig(out)
print("[saved]", out)
