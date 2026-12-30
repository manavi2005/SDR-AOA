#!/usr/bin/env python3
"""Publication figure for TRACK CFO (fleet-as-distributed-frequency-reference).
Reads fresh_campaign/cfo_results.json (+ CFO caches for the split-half overlay).
   python3 fresh_campaign/make_fig_cfo.py
"""
import os, sys, json, math
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exp_cfo as E  # noqa: E402

R = json.load(open(os.path.join(HERE, "cfo_results.json")))
s8 = R["sessions"]["dec8"]; s14 = R["sessions"]["dec14"]

INK = "#1b2838"; GRID = "#d9dee4"
C8 = "#2f6db5"; C14 = "#c2692b"; CPOS = "#3a8a4e"; CNULL = "#9aa4ad"; CBAD = "#b23b3b"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": INK, "axes.labelcolor": INK,
                     "text.color": INK, "xtick.color": INK, "ytick.color": INK,
                     "axes.linewidth": 0.8, "figure.dpi": 140})


def prep(rec, bin_s=30.0):
    """Rebuild the cleaned arrays (mirrors analyse) for the split-half overlay panel."""
    F = E.load_rows(rec); d = E.extract_cfo(rec, F)
    t, ic, cfo, snr, coh, prom, rng = d["t"], d["ic"], d["cfo"], d["snr"], d["coh"], d["prom"], d["rng"]
    keep = (coh >= 0.8) & (snr >= 10) & (prom >= 50) & (rng > 2) & (rng < 200) & (np.abs(cfo) < 4e5)
    t, ic, cfo, snr, rng = t[keep], ic[keep], cfo[keep], snr[keep], rng[keep]
    trim = np.ones(len(cfo), bool)
    for a in np.unique(ic):
        m = np.where(ic == a)[0]; med = np.median(cfo[m]); trim[m[np.abs(cfo[m] - med) > 3000]] = False
    t, ic, cfo, snr, rng = (v[trim] for v in (t, ic, cfo, snr, rng))
    uic, cnt = np.unique(ic, return_counts=True); gac = set(uic[cnt >= 8].tolist())
    gm = np.array([a in gac for a in ic]); t, ic, cfo, snr, rng = (v[gm] for v in (t, ic, cfo, snr, rng))
    o = np.argsort(t); t, ic, cfo, snr, rng = (v[o] for v in (t, ic, cfo, snr, rng))
    acs = np.unique(ic); amap = {a: i for i, a in enumerate(acs)}; aci = np.array([amap[a] for a in ic])
    D = E.doppler_predictor(t, ic, rng); w = np.clip(10 ** (snr / 10), 1, 1e3)
    bi, centers = E.build_bins(t, bin_s)
    return dict(cfo=cfo, aci=aci, D=D, w=w, bi=bi, centers=centers, nbin=len(centers), nac=len(acs))


def split_curves(P, seed=7):
    rs = np.random.default_rng(seed); acs = np.arange(P["nac"]); rs.shuffle(acs)
    hA = set(acs[:P["nac"] // 2].tolist())
    mA = np.array([a in hA for a in P["aci"]]); mB = ~mA

    def fitL(m):
        ac = np.unique(P["aci"][m]); amap = {a: i for i, a in enumerate(ac)}
        acl = np.array([amap[a] for a in P["aci"][m]])
        L, _, _, _ = E.fit_twoway(P["cfo"][m], P["bi"][m], acl, P["D"][m], P["w"][m], P["nbin"], len(ac), True)
        cov = np.array([(P["bi"][m] == b).sum() for b in range(P["nbin"])])
        return np.where(cov >= 3, L, np.nan)
    return fitL(mA), fitL(mB)


fig, ax = plt.subplots(2, 3, figsize=(13.5, 7.4))
fig.suptitle("The aircraft fleet as a distributed frequency reference: blind recovery of receiver LO drift (1090 MHz, 2-ch coherent SDR)",
             fontsize=11.5, fontweight="bold", y=0.985)

# (a) estimator validation -------------------------------------------------
a = ax[0, 0]
est = R["estimator"]
snr = [e["snr_db"] for e in est]; rms = [e["rms_hz"] for e in est]; bias = [abs(e["bias_hz"]) for e in est]
a.plot(snr, rms, "o-", color=C8, lw=1.8, ms=5, label="|error| RMS")
a.plot(snr, bias, "s--", color=CBAD, lw=1.3, ms=4, label="|bias|")
a.axhline(s8["within_resid_std_hz"], color=INK, ls=":", lw=1.2)
a.text(8.4, s8["within_resid_std_hz"] * 1.08, f"real within-aircraft\nscatter {s8['within_resid_std_hz']:.0f} Hz",
       fontsize=7.3, color=INK)
a.set_xlabel("burst SNR (dB)"); a.set_ylabel("CFO estimation error (Hz)")
a.set_title("(a) Robust FFT-peak CFO estimator\nvalidated on synthetic bursts", fontsize=9.5, loc="left")
a.set_yscale("log"); a.legend(frameon=False, fontsize=8); a.grid(True, color=GRID, lw=0.6)

# (b) synthetic positive control: recovery -----------------------------------
b = ax[0, 1]
pc = R["synth_fleet_pos"]; cen = np.array(pc["centers"]) - R["synth_fleet_pos"]["centers"][0]
Lt = np.array(pc["L_true"]) - np.mean(pc["L_true"]); Lh = np.array(pc["L_hat"]) - np.mean(pc["L_hat"])
b.plot(cen, Lt, "-", color=INK, lw=2.2, label="injected L$_{true}$(t)")
b.plot(cen, Lh, "o", color=CPOS, ms=4, label="recovered $\\hat L$(t)")
b.set_xlabel("time (s)"); b.set_ylabel("common CFO (Hz)")
b.set_title(f"(b) Positive control: inject 300 Hz LO drift\ncorr={pc['corr']:.3f}, RMSE={pc['rmse_hz']:.0f} Hz, "
            f"$\\beta$={pc['beta']:+.2f}", fontsize=9.5, loc="left")
b.legend(frameon=False, fontsize=8); b.grid(True, color=GRID, lw=0.6)

# (c) HEADLINE: recovered dec8 drift + split-half overlay --------------------
c = ax[0, 2]
P8 = prep("dec8"); LA, LB = split_curves(P8)
cen8 = np.array(s8["centers"]) - s8["t0"]
L8 = np.array(s8["L_insample"]); L8 = L8 - np.nanmean(L8)
LA = LA - np.nanmean(LA); LB = LB - np.nanmean(LB)
c.plot(cen8, L8, "-", color=C8, lw=2.4, label="full fleet  $\\hat L$(t)", zorder=3)
c.plot(cen8, LA, "--", color="#6aa0d8", lw=1.2, label="fleet half A")
c.plot(cen8, LB, ":", color="#8e5bb5", lw=1.4, label="fleet half B")
c.set_xlabel("time into recording (s)"); c.set_ylabel("receiver LO offset drift (Hz)")
c.set_title(f"(c) dec8 recovered LO drift: {s8['drift_pp_hz']:.0f} Hz pp "
            f"({s8['drift_pp_hz']/1090:.2f} ppm)\nsplit-half corr {s8['splithalf']['median']:+.2f}, "
            f"autocorr {s8['L_autocorr_lag1']:+.2f}", fontsize=9.5, loc="left")
c.legend(frameon=False, fontsize=7.6, loc="upper left")
c.grid(True, color=GRID, lw=0.6)
secpp = c.secondary_yaxis("right", functions=(lambda x: x / 1090.0, lambda x: x * 1090.0))
secpp.set_ylabel("ppm")

# (d) control battery: CV R2 ------------------------------------------------
d = ax[1, 0]
labels = ["dec8\nreal", "dec8\ntime-shuf", "dec14\nreal", "synth\n+ctrl", "synth\nnull"]
vals = [s8["cv_r2"], s8["cv_timeshuf_r2"], s14["cv_r2"], R["synth_fleet_pos"]["cv_r2"], R["synth_fleet_null"]["cv_r2"]]
cols = [C8, CNULL, C14, CPOS, CNULL]
# error bars for the two real sessions (bootstrap CI)
err = [None] * 5
err[0] = [[s8["cv_r2"] - s8["cv_ci"][0]], [s8["cv_ci"][1] - s8["cv_r2"]]]
err[2] = [[s14["cv_r2"] - s14["cv_ci"][0]], [s14["cv_ci"][1] - s14["cv_r2"]]]
xs = np.arange(5)
bars = d.bar(xs, vals, color=cols, width=0.68, edgecolor=INK, lw=0.6)
for i in (0, 2):
    d.errorbar(xs[i], vals[i], yerr=err[i], color=INK, capsize=3, lw=1.1)
d.axhline(0, color=INK, lw=0.8)
d.set_xticks(xs); d.set_xticklabels(labels, fontsize=7.6)
d.set_ylabel("leave-aircraft-out CV R$^2$")
d.set_title("(d) Control battery: signal only where\ntime-alignment is real", fontsize=9.5, loc="left")
d.grid(True, axis="y", color=GRID, lw=0.6)
for i, v in enumerate(vals):
    d.text(xs[i], v + (0.006 if v >= 0 else -0.012), f"{v:.3f}", ha="center", fontsize=7, color=INK)

# (e) Doppler robustness ----------------------------------------------------
e = ax[1, 1]
cats = ["corr(L$_{+D}$,L$_{-D}$)", "L vs fleet-Dopp\n(R$^2$)", "Doppler $\\beta$"]
d8v = [s8["corr_L_withD_noD"], s8["r2_L_vs_fleetDopp"], s8["beta"]]
d8s = [None, None, s8["beta_shuf"]]
x = np.arange(3); wd = 0.36
e.bar(x - wd / 2, d8v, wd, color=C8, edgecolor=INK, lw=0.5, label="dec8")
e.bar([x[2] + wd / 2], [s8["beta_shuf"]], wd, color="#b9c6d6", edgecolor=INK, lw=0.5, label="dec8 Doppler-shuffled")
e.axhline(1.0, color=CPOS, ls="--", lw=1, zorder=0)
e.text(2.35, 1.02, "physical $\\beta$=1", color=CPOS, fontsize=7)
e.set_xticks(x); e.set_xticklabels(cats, fontsize=7.4)
e.set_title("(e) dec8 drift is NOT a Doppler artifact\n(shape invariant to Doppler removal)", fontsize=9.5, loc="left")
e.grid(True, axis="y", color=GRID, lw=0.6); e.legend(frameon=False, fontsize=7.3, loc="upper right")
for xi, v in zip([0, 1], d8v[:2]):
    e.text(xi - wd / 2, v + 0.03, f"{v:.2f}", ha="center", fontsize=7.2)

# (f) Allan deviation -------------------------------------------------------
f = ax[1, 2]
al8 = np.array(R["sessions"]["dec8"]["allan"]); al14 = np.array(R["sessions"]["dec14"]["allan"])
f.loglog(al8[:, 0], al8[:, 1], "o-", color=C8, lw=1.8, ms=5, label="dec8 (1171 s)")
f.loglog(al14[:, 0], al14[:, 1], "s--", color=C14, lw=1.5, ms=4, label="dec14 (288 s)")
# tau^+1 drift reference
tt = np.array([30, 240]); ref = al8[0, 1] * (tt / al8[0, 0])
f.loglog(tt, ref, ":", color=INK, lw=1.1)
f.text(95, ref[0] * 1.5, r"$\sigma_y\propto\tau$ (drift)", fontsize=7.4, color=INK, rotation=22)
f.set_xlabel(r"averaging time $\tau$ (s)"); f.set_ylabel(r"Allan deviation $\sigma_y(\tau)$")
f.set_title("(f) Blind oscillator stability\nfrom the fleet (fractional freq.)", fontsize=9.5, loc="left")
f.legend(frameon=False, fontsize=8); f.grid(True, which="both", color=GRID, lw=0.5)

fig.tight_layout(rect=[0, 0, 1, 0.965])
out = os.path.join(HERE, "fig_cfo.png")
fig.savefig(out, bbox_inches="tight")
print("wrote", out)
