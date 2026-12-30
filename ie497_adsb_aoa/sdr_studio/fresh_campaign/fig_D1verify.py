#!/usr/bin/env python3
"""Publication figure for the independent D1 (track-CFO / distributed frequency reference)
verification. Reads D1verify_results.json. Repro: python3 fresh_campaign/fig_D1verify.py"""
import os, json, math
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
R = json.load(open(os.path.join(HERE, "D1verify_results.json")))
d8 = R["sessions"]["dec8"]; d14 = R["sessions"]["dec14"]

plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": 0.3,
                     "axes.titlesize": 10, "figure.dpi": 130})
fig, ax = plt.subplots(2, 3, figsize=(15, 8.5))

# ---- A: recovered common component L(t) vs fleet-mean Doppler (dec8)
a = ax[0, 0]
c = np.array(d8["centers"]); c = (c - c[0]) / 60.0
L = np.array(d8["L_cv"]); L = L - L.mean()
fd = np.array(d8["fleet_dopp"]); fd = fd - fd.mean()
a.plot(c, L, "-o", ms=3, lw=1.6, color="#1f5fb4", label="recovered L(t) (held-out CV)")
a.plot(c, fd, "-", lw=1.2, color="#d08a1d", alpha=0.9, label="fleet-mean Doppler")
a.axhline(0, color="k", lw=0.6)
a.set_xlabel("time into recording (min)"); a.set_ylabel("frequency (Hz, demeaned)")
a.set_title(f"A  dec8 common component L(t)\ndrift {d8['drift_pp_hz']:.0f} Hz pp = {d8['drift_ppm_pp']:.2f} ppm; "
            f"lag-1 ac {d8['L_autocorr_lag1']:+.2f}")
a.legend(fontsize=7, loc="upper right")

# ---- B: permutation + circular-shift nulls vs real CV R2 (dec8)
b = ax[0, 1]
perm = np.array(d8["perm"]); circ = np.array(d8["circ"])
bins = np.linspace(min(perm.min(), circ.min(), -0.01), max(circ.max(), d8["cv_r2"]) * 1.1, 45)
b.hist(perm, bins=bins, color="#9aa7b4", alpha=0.75, label=f"time-shuffle null (p={d8['perm_p']:.3f})")
b.hist(circ, bins=bins, color="#c58fb0", alpha=0.6, label=f"circ-shift null (p={d8['circ_p']:.3f})")
b.axvline(d8["cv_r2"], color="#b4231f", lw=2.2, label=f"real CV R$^2$={d8['cv_r2']:.3f}")
b.set_xlabel("leave-aircraft-out CV R$^2$"); b.set_ylabel("null draws")
b.set_title("B  dec8 null distributions\n(real exceeds both nulls)")
b.legend(fontsize=7)

# ---- C: bootstrap over aircraft — honest CI vs the prior's (invalid) fold-shuffle CI
cc = ax[0, 2]
bl = np.array(d8["boot_dist"]); bc = np.array(d8["bootc_dist"])
bins = np.linspace(min(bl.min(), bc.min(), 0) - 0.01, max(bl.max(), bc.max()) * 1.02, 45)
cc.hist(bl, bins=bins, color="#7fb27f", alpha=0.6, label=f"cluster boot (leaky)\nCI[{d8['boot_ci'][0]:.3f},{d8['boot_ci'][1]:.3f}]")
cc.hist(bc, bins=bins, color="#3c7a3c", alpha=0.55, label=f"cluster boot (leak-free)\nCI[{d8['bootc_ci'][0]:.3f},{d8['bootc_ci'][1]:.3f}]")
cc.axvline(d8["cv_r2"], color="#b4231f", lw=2, label=f"point {d8['cv_r2']:.3f}")
cc.axvspan(0.014, 0.086, color="#1f5fb4", alpha=0.18, label="PRIOR reported CI\n[0.014,0.086] (invalid)")
cc.axvline(0, color="k", lw=0.8, ls=":")
cc.set_xlabel("CV R$^2$ (resampling aircraft)"); cc.set_ylabel("bootstrap draws")
cc.set_title("C  honest aircraft-level CI is far wider\nthan the prior fold-shuffle CI")
cc.legend(fontsize=6.3, loc="upper right")

# ---- D: split-half fleet reproducibility (both sessions)
dd = ax[1, 0]
sh8 = d8["splithalf"]; sh14 = d14["splithalf"]
meds = [sh8["median"], sh14["median"]]
lo_err = [sh8["median"] - sh8["q25"], sh14["median"] - sh14["q25"]]
hi_err = [sh8["q75"] - sh8["median"], sh14["q75"] - sh14["median"]]
dd.bar([0, 1], meds, yerr=[lo_err, hi_err], color=["#1f5fb4", "#b4231f"], capsize=6, width=0.55)
dd.axhline(0, color="k", lw=0.8)
dd.set_xticks([0, 1]); dd.set_xticklabels([f"dec8\nfrac>0={sh8['frac_pos']:.2f}", f"dec14\nfrac>0={sh14['frac_pos']:.2f}"])
dd.set_ylabel("split-half L(t) corr (median, IQR)")
dd.set_title("D  disjoint-fleet-half reproducibility\n(dec8 strong, dec14 ~0)")
dd.set_ylim(-0.4, 1.0)

# ---- E: Allan deviation (dec8) with tau^1 reference
ee = ax[1, 1]
al = np.array(d8["allan"]); tau = al[:, 0]; sy = al[:, 1] * 1e9
ee.loglog(tau, sy, "-o", color="#1f5fb4", label="σ_y(τ) dec8")
ref = sy[0] * (tau / tau[0])
ee.loglog(tau, ref, "--", color="gray", label="τ$^{1}$ (freq drift)")
ee.set_xlabel("τ (s)"); ee.set_ylabel("Allan dev σ_y (ppb)")
ee.set_title("E  dec8 Allan deviation ∝ τ\n(free-running-oscillator drift signature)")
ee.legend(fontsize=7)

# ---- F: cross-session headline table
ff = ax[1, 2]; ff.axis("off")
rows = [
    ["metric", "dec8", "dec14"],
    ["bursts / aircraft", f"{d8['n_bursts']} / {d8['n_ac']}", f"{d14['n_bursts']} / {d14['n_ac']}"],
    ["span (s)", f"{d8['span_s']:.0f}", f"{d14['span_s']:.0f}"],
    ["CV R² (leave-ac-out)", f"{d8['cv_r2']:+.4f}", f"{d14['cv_r2']:+.4f}"],
    ["boot CI (leak-free)", f"[{d8['bootc_ci'][0]:.3f},{d8['bootc_ci'][1]:.3f}]", f"[{d14['bootc_ci'][0]:.3f},{d14['bootc_ci'][1]:.3f}]"],
    ["time-shuffle p", f"{d8['perm_p']:.4f}", f"{d14['perm_p']:.3f}"],
    ["circ-shift p", f"{d8['circ_p']:.3f}", f"{d14['circ_p']:.3f}"],
    ["drift (ppm pp)", f"{d8['drift_ppm_pp']:.2f}", f"{d14['drift_ppm_pp']:.2f}"],
    ["L lag-1 autocorr", f"{d8['L_autocorr_lag1']:+.2f}", f"{d14['L_autocorr_lag1']:+.2f}"],
    ["split-half corr", f"{d8['splithalf']['median']:+.2f}", f"{d14['splithalf']['median']:+.2f}"],
    ["within-ac σ (Hz)", f"{d8['within_resid_std_hz']:.0f}", f"{d14['within_resid_std_hz']:.0f}"],
    ["verdict", "POSITIVE", "NULL"],
]
tbl = ff.table(cellText=rows, loc="center", cellLoc="center")
tbl.auto_set_font_size(False); tbl.set_fontsize(7.5); tbl.scale(1, 1.35)
for j in range(3):
    tbl[0, j].set_facecolor("#333"); tbl[0, j].set_text_props(color="w", fontweight="bold")
for i in range(1, len(rows)):
    tbl[i, 1].set_facecolor("#e7f0fb"); tbl[i, 2].set_facecolor("#fbe9e7")
ff.set_title("F  cross-session headline (dec8 vs dec14)")

fig.suptitle("Independent verification — fleet-common CFO (hyp D1): dec8 reproduces a ~1.3 ppm common drift; "
             "dec14 is a null; honest aircraft-level CI far wider than prior", fontsize=11, y=0.995)
fig.tight_layout(rect=[0, 0, 1, 0.97])
out = os.path.join(HERE, "fig_D1verify.png")
fig.savefig(out, bbox_inches="tight")
print("wrote", out)
