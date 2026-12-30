#!/usr/bin/env python3
"""Hero figure for the layered ADS-B threat model: attack x defense matrix
(left) + the two-observable decision plane (right). Reads static/data/threat_model.json."""
import json, os, math
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, FancyArrowPatch
from matplotlib.colors import LinearSegmentedColormap

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = json.load(open(os.path.join(HERE, "static/data/threat_model.json")))
A = S["attacks"]

BG, PANEL, EDGE = "#0c1218", "#0f1620", "#2d4053"
TXT, MUT = "#dbe6f0", "#9fb2c4"
COL = dict(a="#4fd1c5", b="#5aa9ff", warn="#f2b45b", bad="#ef6f6f", good="#5fd38a", src="#ffd166", mut="#6b7f93")
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": PANEL, "axes.edgecolor": EDGE,
    "text.color": TXT, "axes.labelcolor": MUT, "xtick.color": MUT, "ytick.color": MUT, "font.size": 11})

# AUC -> color: 0.5 (chance, red) .. 0.75 (amber) .. 1.0 (green)
cmap = LinearSegmentedColormap.from_list("auc", [(0.0, "#5a2330"), (0.35, COL["bad"]),
       (0.6, COL["warn"]), (1.0, COL["good"])])
def ac(v): return cmap(np.clip((v - 0.5) / 0.5, 0, 1))

LAYERS = [("self_report", "Self-report\nbits"), ("bearing", "Coherent\nbearing"),
          ("crystal", "Crystal\nfingerprint"), ("fused", "Fused\nmonitor")]
fig = plt.figure(figsize=(17.5, 8.6))
gs = fig.add_gridspec(1, 2, width_ratios=[1.32, 1.0], wspace=0.16, left=0.205, right=0.975, top=0.80, bottom=0.235)

# ---- LEFT: matrix -------------------------------------------------------------
ax = fig.add_subplot(gs[0, 0]); ax.set_facecolor(BG)
nR, nC = len(A), len(LAYERS)
ax.set_xlim(-0.02, nC); ax.set_ylim(-0.6, nR + 1.05)
for j, (key, lab) in enumerate(LAYERS):
    ax.text(j + 0.5, nR + 0.12, lab, ha="center", va="bottom", fontsize=11.5, color=TXT, fontweight="bold", linespacing=0.95)
for i, row in enumerate(A):
    yy = nR - 1 - i
    nm = row["name"]
    ax.text(-0.08, yy + 0.5, nm, ha="right", va="center", fontsize=10.5,
            color=(COL["bad"] if row.get("residual") else TXT), fontweight="bold")
    for j, (key, lab) in enumerate(LAYERS):
        if key == "self_report":
            auc, det, bc = 0.5, 0.0, True
        else:
            auc = row[f"auc_{key}"]; det = row[key]
            bc = (row.get("bc_bearing") if key == "bearing" else
                  row.get("bc_crystal") if key == "crystal" else
                  (row.get("bc_bearing") and row.get("bc_crystal")))
        ax.add_patch(Rectangle((j + 0.04, yy + 0.06), 0.92, 0.88, facecolor=ac(auc),
                     edgecolor=EDGE, lw=1.0, alpha=0.95,
                     hatch=("////" if bc and key != "self_report" else None)))
        if key == "self_report":
            ax.text(j + 0.5, yy + 0.58, "0%", ha="center", va="center", fontsize=15,
                    color="#0c1218", fontweight="bold")
            ax.text(j + 0.5, yy + 0.30, "forgeable", ha="center", va="center", fontsize=7.5, color="#13202b", style="italic")
        else:
            ax.text(j + 0.5, yy + 0.60, f"{auc:.2f}" + ("†" if bc else ""), ha="center", va="center", fontsize=15,
                    color="#0c1218", fontweight="bold")
            ax.text(j + 0.5, yy + 0.30, ("by construction" if bc else f"{det*100:.0f}% @5%FA"), ha="center", va="center",
                    fontsize=7.6, color="#13202b", style=("italic" if bc else "normal"))
ax.annotate("residual attack surface —\ntrips neither physical check",
            xy=(nC - 0.5, 0.5), xytext=(nC - 0.5, -0.5), ha="center", va="center",
            fontsize=9.5, color=COL["bad"], fontweight="bold", linespacing=1.1,
            arrowprops=dict(arrowstyle="-", color=COL["bad"], lw=0))
ax.set_xticks([]); ax.set_yticks([])
for s in ax.spines.values(): s.set_visible(False)
ax.text(nC / 2, nR + 0.74, "cell = separability (AUC, 0.50 = chance; 95% track-bootstrap CI ±0.02–0.08 on measured cells, n=36) · †/hatch = chance by construction, not measured",
        ha="center", va="bottom", fontsize=8.0, color=MUT, transform=ax.transData)

# ---- RIGHT: decision plane ----------------------------------------------------
ax2 = fig.add_subplot(gs[0, 1])
SC = S["scatter"]
order = [("legit", "legit", COL["good"]), ("naive_position", "naive position", COL["bad"]),
         ("range_onbearing", "on-bearing range", "#c77dff"), ("identity_replay", "identity replay", COL["warn"]),
         ("crystal_clone", "crystal-clone", COL["b"]), ("perfect", "matched + cloned (residual)", "#ffffff")]
ax2.add_patch(Rectangle((-2, -2), 3.65, 3.65, facecolor=COL["good"], alpha=0.08, lw=0, zorder=0))
for key, lab, c in order:
    pts = SC.get(key, [])
    if not pts: continue
    za = np.clip([p["za"] for p in pts], -2, 12); zc = np.clip([p["zc"] for p in pts], -2, 12)
    ax2.scatter(za, zc, s=46 if key in ("legit", "perfect") else 30,
                c=c, alpha=0.88, lw=(0.8 if key == "perfect" else 0),
                edgecolors=("#6b7f93" if key == "perfect" else "none"), label=lab, zorder=(5 if key in ("legit","perfect") else 3))
ax2.axvline(1.65, color=MUT, ls="--", lw=1); ax2.axhline(1.65, color=MUT, ls="--", lw=1)
ax2.text(1.45, 1.45, "trusted corner\n(legit + the residual adversary)", color=COL["good"],
         fontsize=8.2, va="top", ha="right", linespacing=1.0)
ax2.text(6.4, 11.4, "> 12 (off scale)", color=MUT, fontsize=7.5, style="italic")
ax2.set_xlim(-2, 12.6); ax2.set_ylim(-2, 12.6)
ax2.set_xlabel("bearing mismatch  (z)   →   wrong place")
ax2.set_ylabel("crystal mismatch  (z)   →   wrong hardware")
ax2.set_title("Two independent physical checks", color=TXT, fontsize=12.5, pad=8)
ax2.legend(facecolor=PANEL, edgecolor=EDGE, labelcolor=MUT, fontsize=8.3, loc="lower right", framealpha=0.95)
ax2.grid(color="#1b2836", lw=0.4)

# ---- FOOTER: an observable we tested that carries NO separating signal here ---
DN = S.get("doppler_null")
if DN:
    fig.text(0.205, 0.175, "A third observable we tested — and it does not separate on this hardware",
             ha="left", va="center", fontsize=10.5, color=TXT, fontweight="bold")
    axd = fig.add_axes([0.205, 0.045, 0.165, 0.112]); axd.set_facecolor(PANEL)
    hist = np.array(DN["hist"])
    axd.hist(hist, bins=np.linspace(-0.6, 1.05, 18), color=COL["warn"], alpha=0.85, edgecolor=EDGE, lw=0.5)
    axd.axvline(0.0, color=MUT, ls=":", lw=1.1)
    axd.axvline(1.0, color=COL["good"], ls="--", lw=1.3)
    axd.text(1.0, axd.get_ylim()[1] * 0.96, "if Doppler\nworked → r≈1", color=COL["good"], fontsize=7.0,
             ha="right", va="top", linespacing=0.95)
    axd.text(0.0, axd.get_ylim()[1] * 0.96, "measured\nr≈0", color=MUT, fontsize=7.0, ha="center", va="top", linespacing=0.95)
    axd.set_xlim(-0.65, 1.1); axd.set_xlabel("per-track Doppler consistency  r", fontsize=8.0, labelpad=2)
    axd.set_yticks([]); axd.tick_params(labelsize=7.5)
    for s in axd.spines.values(): s.set_edgecolor(EDGE)
    fig.text(0.40, 0.108,
             "Doppler (radial velocity).  The measured carrier shift should track the ADS-B-predicted\n"
             f"range rate — if it separated, per-track r ≈ 1.  Instead r = {DN['r_median']:+.2f} ± {DN['r_std']:.2f} "
             f"(n = {DN['n_tracks']} tracks, {DN['n_msgs']} msgs; pooled r = {DN['pooled_r']}, p = {DN['pooled_p']}).",
             ha="left", va="center", fontsize=9.0, color=MUT, linespacing=1.25)
    fig.text(0.40, 0.055,
             f"Cause is the hardware, not the protocol: per-message carrier jitter (~{DN['jitter_hz']:.0f} Hz) is "
             f"~{DN['ratio']:.0f}× the Doppler swing (~{DN['swing_hz']:.0f} Hz) at 2.4 MSPS, so the signal is buried.\n"
             "A spoofer's faked trajectory is therefore indistinguishable from a real one here — revisit at ≥5 MSPS.",
             ha="left", va="center", fontsize=9.0, color=MUT, linespacing=1.25)
    fig.add_artist(plt.Line2D([0.205, 0.975], [0.205, 0.205], color=EDGE, lw=0.8, transform=fig.transFigure))

fig.suptitle("A layered defense for an unauthenticated protocol — what a free bit-flip can't fake",
             color=TXT, fontsize=16, fontweight="bold", x=0.5, y=0.95)
fig.text(0.5, 0.885, "ADS-B attack classes × physical defense layers · simulated attacks against real dec-14 two-channel traffic (n = 36 tracks)",
         ha="center", color=MUT, fontsize=10.5)
out = os.path.join(HERE, "wow/threat_model.png")
fig.savefig(out, dpi=135, facecolor=BG)
print("wrote", out)
