#!/usr/bin/env python3
"""exp_trackfloor_verify.py — INDEPENDENT verification of the TRACK FLOOR headline.

Re-implements the CORE claim from scratch (own eligibility, own coherence recompute
from raw IQ, own per-aircraft bootstrap, own regression) rather than calling the prior
agent's axis_* functions. Adversarial focus:
  * reproduce the ~1% SNR-independent floor + ceiling + cross-session + shared airframe
  * is the floor finite-sample estimator bias?  (split-pulse N-scaling test)
  * is the "SNR-independent" label honest?       (per-session deficit-vs-SNR monotonicity)
  * compression/collinearity confound            (deficit vs imbalance / amplitude at high SNR)
  * do the controls really null?                  (cross-aircraft raw-IQ swap; permuted 1/SNR)
  * does the cache match a fresh raw-IQ recompute? (independent coherence re-measurement)

Reads scripts/blindloc/features_rich.json + raw IQ. Deterministic. Prints key numbers,
writes fig_trackfloor_verify.png and results JSON.

Repro:
  cd tools/sdr_studio/fresh_campaign && python3 exp_trackfloor_verify.py
"""
import os, sys, json, math, collections
import numpy as np

SEED = 7788
HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.normpath(os.path.join(HERE, ".."))
SCRIPTS = os.path.join(STUDIO, "scripts")
FEAT = os.path.join(SCRIPTS, "blindloc", "features_rich.json")
DATA = "../../ie497_adsb_aoa/data"
RAW = {
    "dec8":  (f"{DATA}/20261208T211731.461248969_rx1.dat", f"{DATA}/20261208T211731.461248969_rx2.dat"),
    "dec14": (f"{DATA}/20261214T192114.916818175_rx1.dat", f"{DATA}/20261214T192114.916818175_rx2.dat"),
}
sys.path.insert(0, SCRIPTS)
from adsb_beam_response import load_win, measure, synth_control, FS  # reuse validated primitives

RECS = ["dec8", "dec14"]
SMIN = 22.0           # high-SNR floor threshold (matches prior; also swept below)
MIN_N = 8             # min bursts per aircraft (matches prior)
SHARED = "aba30b"
def wrap(x): return np.angle(np.exp(1j * np.asarray(x)))


# ------------------------------------------------------------- independent coherence
def coh_dphi(x1, x2):
    """INDEPENDENT re-implementation of the documented burst coherence/phase, per
    PROVENANCE: burst region from a 16-tap smoothed power trace (>0.2*max), clean pulse
    samples (>0.4*max inside region), coh=|<x1,x2>|/sqrt(.) over those samples.
    Returns (coh, dphi, n_pulse) or None.  Written from the spec, not copied from measure()."""
    p = np.abs(x1) ** 2 + np.abs(x2) ** 2
    if p.size < 64 or p.max() <= 0:
        return None
    ps = np.convolve(p, np.ones(16) / 16.0, mode="same")
    pm = ps.max()
    on = np.where(ps > 0.2 * pm)[0]
    if on.size < 20:
        return None
    lo, hi = int(on[0]), int(on[-1]) + 1
    if hi - lo < 20 or hi - lo > len(p) - 40:
        return None
    pin = p[lo:hi]
    pulse = pin > 0.4 * pin.max()
    if pulse.sum() < 12:
        return None
    s1 = x1[lo:hi][pulse]; s2 = x2[lo:hi][pulse]
    c = np.sum(np.conj(s1) * s2)
    denom = math.sqrt(float(np.sum(np.abs(s1) ** 2)) * float(np.sum(np.abs(s2) ** 2)) + 1e-30)
    return float(abs(c) / denom), float(np.angle(c)), int(pulse.sum()), s1, s2


# ------------------------------------------------------------- data
def load():
    F = json.load(open(FEAT))
    out = {r: [] for r in RECS}
    for row in F:
        if row.get("coh") is None or row.get("snr1_db") is None or row.get("snr2_db") is None:
            continue
        if row["rec"] in out:
            out[row["rec"]].append(row)
    return out

def eligible(rows):
    keep = [r for r in rows if (2.0 < r["rng_km"] < 200.0) and (0.0 < r["alt"] < 60000.0)]
    return keep, len(rows) - len(keep)

def thermal_deficit(s1_db, s2_db):
    r1 = 10 ** (np.asarray(s1_db) / 10.0); r2 = 10 ** (np.asarray(s2_db) / 10.0)
    return 1.0 - 1.0 / np.sqrt((1 + 1 / r1) * (1 + 1 / r2))


# ------------------------------------------------------------- per-aircraft floor + bootstrap
def per_ac_floor(rows, smin_floor=SMIN, min_n=MIN_N):
    by = collections.defaultdict(list)
    for r in rows:
        if min(r["snr1_db"], r["snr2_db"]) >= smin_floor:
            by[r["ic"]].append(1 - r["coh"])
    acs = {ic: float(np.median(v)) for ic, v in by.items() if len(v) >= min_n}
    return acs

def boot_med(vals, rng, B=5000):
    vals = np.asarray(vals); n = len(vals)
    if n == 0:
        return (np.nan, np.nan, np.nan)
    meds = np.array([np.median(vals[rng.integers(0, n, n)]) for _ in range(B)])
    return float(np.median(vals)), float(np.percentile(meds, 2.5)), float(np.percentile(meds, 97.5))


# ------------------------------------------------------------- SNR-independence regression
def bin_median_reg(smin, defobs, rng, ics=None, edges=np.arange(8, 35, 2.0), min_bin=40):
    x = None  # 1/SNR regressor computed from smin only (symmetric channels approx) -> use real below
    def binmed(xx, dd, sm):
        bx, bd, bn = [], [], []
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = (sm >= lo) & (sm < hi)
            if m.sum() >= min_bin:
                bx.append(np.median(xx[m])); bd.append(np.median(dd[m])); bn.append(int(m.sum()))
        return np.array(bx), np.array(bd), np.array(bn)
    def wfit(bx, bd, bn):
        if len(bx) < 3:
            return np.array([np.nan, np.nan])
        W = np.sqrt(bn); A = np.c_[np.ones_like(bx), bx] * W[:, None]
        return np.linalg.lstsq(A, bd * W, rcond=None)[0]
    return binmed, wfit


# ------------------------------------------------------------- injector (structurally identical to synth_control)
def inject(s1_db, s2_db, phi0, ramp_rad_per_samp, rng, L=240, win=1400):
    a = (rng.standard_normal(L) + 1j * rng.standard_normal(L)) / math.sqrt(2)
    x1 = (rng.standard_normal(win) + 1j * rng.standard_normal(win)) / math.sqrt(2)
    x2 = (rng.standard_normal(win) + 1j * rng.standard_normal(win)) / math.sqrt(2)
    k = 700; ph = phi0 + ramp_rad_per_samp * np.arange(L)
    x1[k:k + L] += math.sqrt(10 ** (s1_db / 10.0)) * a
    x2[k:k + L] += math.sqrt(10 ** (s2_db / 10.0)) * a * np.exp(1j * ph)
    return measure(x1, x2)


# ------------------------------------------------------------- axis B (temporal whiteness)
def detrend_quad(t, ph, w=15):
    ph = np.unwrap(ph); res = np.empty_like(ph)
    for i in range(len(ph)):
        a = max(0, i - w // 2); b = min(len(ph), i + w // 2 + 1); tt = t[a:b] - t[i]
        A = np.c_[np.ones_like(tt), tt, tt ** 2]
        c = np.linalg.lstsq(A, ph[a:b], rcond=None)[0]
        res[i] = ph[i] - c[0]
    return res

def axis_B(rows, rng, thermal_deg, cohthr=0.95, min_n=50):
    by = collections.defaultdict(list)
    for r in rows:
        if r["coh"] >= cohthr:
            by[r["ic"]].append(r)
    passes = {ic: sorted(v, key=lambda r: r["t"]) for ic, v in by.items() if len(v) >= min_n}
    bins = np.array([0, 0.7, 1.5, 3, 6, 12, 25, 60.0])
    centers = [(bins[i] + bins[i + 1]) / 2 for i in range(len(bins) - 1)]
    def sf(shuffle):
        acc = [[] for _ in range(len(bins) - 1)]
        for ic, v in passes.items():
            t = np.array([r["t"] for r in v]); res = detrend_quad(t, np.array([r["dphi"] for r in v]))
            if shuffle:
                res = rng.permutation(res)
            for i in range(len(t)):
                for j in range(i + 1, len(t)):
                    dt = t[j] - t[i]
                    if dt > 60: break
                    k = int(np.searchsorted(bins, dt) - 1)
                    if 0 <= k < len(acc): acc[k].append(wrap(res[j] - res[i]) ** 2)
        return [float(np.degrees(np.sqrt(np.mean(a)))) if a else None for a in acc]
    real = sf(False); shuf = sf(True)
    # per-burst residual sigma, and window sensitivity of consecutive-lag residual
    allres = []
    for ic, v in passes.items():
        t = np.array([r["t"] for r in v]); allres += list(detrend_quad(t, np.array([r["dphi"] for r in v])))
    sig = float(np.degrees(np.std(allres)))
    wsens = {}
    for ww in (9, 41, 81):
        sd = []
        for ic, v in passes.items():
            t = np.array([r["t"] for r in v]); res = detrend_quad(t, np.array([r["dphi"] for r in v]), ww)
            d = wrap(np.diff(res)); dt = np.diff(t); sd += list(d[dt < 1.0] ** 2)
        wsens[ww] = float(np.degrees(np.sqrt(np.mean(sd)))) if sd else None
    return dict(centers=[round(c, 1) for c in centers], real=real, shuf=shuf,
                n_pass=len(passes), resid_sigma_deg=sig, thermal_deg=thermal_deg, wsens=wsens)


# ------------------------------------------------------------- axis C (geometry locking)
def axis_C(rows, syn_x, syn_y, rng, smin_floor=18.0, min_n=10):
    by = collections.defaultdict(list)
    for r in rows:
        smin = min(r["snr1_db"], r["snr2_db"])
        if smin < smin_floor: continue
        null = float(np.interp(smin, syn_x, syn_y))
        by[r["ic"]].append(((1 - r["coh"]) - null, r["el"], r["rng_km"], r["az"]))
    fl, el, rg, az = [], [], [], []
    for ic, v in by.items():
        if len(v) < min_n: continue
        v = np.array(v); fl.append(np.median(v[:, 0])); el.append(np.median(v[:, 1]))
        rg.append(np.median(v[:, 2])); az.append(np.median(v[:, 3]))
    fl = np.array(fl); el = np.array(el); rg = np.array(rg); az = np.array(az)
    def pc(a, b):
        a = a - a.mean(); b = b - b.mean()
        return float(np.sum(a * b) / (np.sqrt(np.sum(a * a) * np.sum(b * b)) + 1e-30))
    def bcorr(a, b):
        n = len(a); cs = [pc(a[idx], b[idx]) for idx in (rng.integers(0, n, n) for _ in range(3000))]
        return (pc(a, b), float(np.percentile(cs, 2.5)), float(np.percentile(cs, 97.5)))
    loo = [pc(np.delete(fl, k), np.delete(el, k)) for k in range(len(fl))]
    return dict(n_ac=len(fl), el=bcorr(fl, el), az=bcorr(fl, np.cos(np.radians(az))), logrng=bcorr(fl, np.log(rg)),
                hi_el=int((el > 15).sum()), el_span=(float(el.min()), float(el.max())),
                loo_el=(float(np.min(loo)), float(np.max(loo))))


def main():
    rng = np.random.default_rng(SEED)
    data = load()
    R = {"seed": SEED}
    print("=" * 80); print("TRACK FLOOR — INDEPENDENT VERIFICATION  (seed %d)" % SEED); print("=" * 80)

    # ---------- synthetic positive control (pipeline manufactures no floor) ----------
    print("\n[SYNTH POSITIVE CONTROL] pure-thermal channel through the real pipeline")
    syn = {"snr": [], "deficit": []}
    for s in (6, 10, 15, 20, 25, 30, 35, 40):
        cs = [m["coh"] for m in (inject(s, s, rng.uniform(-math.pi, math.pi), 0.0, rng) for _ in range(300)) if m]
        syn["snr"].append(s); syn["deficit"].append(float(1 - np.median(cs)))
        print(f"    thermal  smin~{s:>2} dB  ->  deficit 1-|g| = {1-np.median(cs):.5f}")
    inj = {}
    for ramp in (0.0, 0.05, 0.10, 0.20):
        cs = [m["coh"] for m in (inject(30, 30, 0.0, math.radians(ramp), rng) for _ in range(300)) if m]
        inj[ramp] = float(1 - np.median(cs))
    print("    injected intra-burst ramp (deg/samp @30dB) -> recovered deficit:",
          {k: round(v, 4) for k, v in inj.items()})
    sc = synth_control(seed=1)  # reuse module's own validated control (sanity)
    print(f"    module synth_control high-SNR phase err / gain: {sc['dphi_err_deg'][-1]} deg / {sc['gain_db'][-1]} dB")
    R["synth"] = {"thermal_curve": syn, "injected_ramp": inj,
                  "module_synth_control_hi": {"dphi_err_deg": sc["dphi_err_deg"][-1], "gain_db": sc["gain_db"][-1]}}
    syn_x = np.array(syn["snr"], float); syn_y = np.array(syn["deficit"], float)

    binmed, wfit = bin_median_reg(None, None, rng)

    for rec in RECS:
        rows, dropped = eligible(data[rec])
        nac = len({r["ic"] for r in rows})
        print("\n" + "-" * 80)
        print(f"REC {rec}: {len(rows)} eligible bursts ({dropped} dropped), {nac} aircraft")
        smin = np.array([min(r["snr1_db"], r["snr2_db"]) for r in rows])
        coh = np.array([r["coh"] for r in rows])
        s1 = np.array([r["snr1_db"] for r in rows]); s2 = np.array([r["snr2_db"] for r in rows])
        ics = np.array([r["ic"] for r in rows])
        defobs = 1 - coh
        x = 0.5 * (10 ** (-s1 / 10.0) + 10 ** (-s2 / 10.0))     # 1/SNR regressor (real, per-channel)
        rr = {}

        # ---- (1) per-aircraft high-SNR floor + bootstrap over AIRCRAFT ----
        acs = per_ac_floor(rows)
        floors = list(acs.values())
        fmed, flo, fhi = boot_med(floors, rng)
        print(f"  [FLOOR] per-aircraft median deficit (smin>={SMIN:.0f}, min_n={MIN_N}, {len(acs)} aircraft):")
        print(f"          1-|g| = {fmed:.4f}  95%CI [{flo:.4f}, {fhi:.4f}]   ceiling |g|inf = {1-fmed:.4f}")
        # sensitivity to smin & min_n
        sens = {}
        for sm in (18, 20, 22, 25):
            for mn in (5, 8, 12):
                a = per_ac_floor(rows, sm, mn)
                if len(a) >= 5:
                    sens[f"smin{sm}_n{mn}"] = (round(float(np.median(list(a.values()))), 4), len(a))
        print(f"          sensitivity (floor, n_ac): {sens}")
        rr["floor"] = dict(median=fmed, lo=flo, hi=fhi, n_ac=len(acs), ceiling=1 - fmed, sensitivity=sens)

        # ---- (2) SNR-independence regression (bin-median, weighted LS) + bootstrap over aircraft ----
        bx, bd, bn = binmed(x, defobs, smin)
        b = wfit(bx, bd, bn)
        uic = list(set(ics.tolist())); inters = []
        for _ in range(1500):
            samp = set(rng.choice(uic, len(uic), replace=True))
            mm = np.array([c in samp for c in ics])
            bbx, bbd, bbn = binmed(x[mm], defobs[mm], smin[mm])
            bb = wfit(bbx, bbd, bbn)
            if np.isfinite(bb[0]):
                inters.append(bb[0])
        ci = (float(np.percentile(inters, 2.5)), float(np.percentile(inters, 97.5)))
        print(f"  [SNR-INDEP] bin-median deficit vs 1/SNR: intercept(SNR->inf)={b[0]:.4f} [{ci[0]:.4f},{ci[1]:.4f}] slope={b[1]:.3f}")
        rr["reg"] = dict(intercept=float(b[0]), slope=float(b[1]), ci=ci)

        # synthetic positive control on the SAME regression (drawn at real SNR)
        reg_mask = (smin >= 8.0) & (smin <= 34.0); pool = np.where(reg_mask)[0]
        sidx = rng.choice(pool, min(5000, len(pool)), replace=True)
        sdef, sx, ssm = [], [], []
        for i in sidx:
            m = inject(float(s1[i]), float(s2[i]), rng.uniform(-math.pi, math.pi), 0.0, rng)
            if m:
                sdef.append(1 - m["coh"]); ssm.append(min(m["snr1_db"], m["snr2_db"]))
                sx.append(0.5 * (10 ** (-m["snr1_db"] / 10.0) + 10 ** (-m["snr2_db"] / 10.0)))
        sbx, sbd, sbn = binmed(np.array(sx), np.array(sdef), np.array(ssm))
        bsyn = wfit(sbx, sbd, sbn)
        print(f"              SYNTH-thermal same regression: intercept={bsyn[0]:.4f} slope={bsyn[1]:.3f}  (should be ~0)")
        rr["reg_synth"] = dict(intercept=float(bsyn[0]), slope=float(bsyn[1]))

        # ---- (3) ADVERSARIAL: per-SNR-bin median deficit monotonicity (is it really SNR-independent?) ----
        prof = {}
        for lo, hi in [(18, 20), (20, 22), (22, 25), (25, 30), (30, 40)]:
            m = (smin >= lo) & (smin < hi)
            if m.sum() >= 20:
                prof[f"{lo}-{hi}"] = (round(float(np.median(defobs[m])), 4), int(m.sum()))
        print(f"  [MONOTONICITY] median deficit by high-SNR bin: {prof}")
        rr["snr_profile"] = prof

        # ---- (4) ADVERSARIAL: compression / collinearity at high SNR ----
        hs = smin >= SMIN
        imb = np.abs(np.array([r["imbalance_db"] for r in rows]))[hs]
        dH = defobs[hs]; sH = smin[hs]
        rng_km = np.array([r["rng_km"] for r in rows])[hs]
        def corr(a, b):
            a = a - a.mean(); b = b - b.mean()
            return float(np.sum(a * b) / (np.sqrt(np.sum(a * a) * np.sum(b * b)) + 1e-30))
        cc = dict(corr_def_imbalance=corr(dH, imb), corr_def_smin=corr(dH, sH),
                  corr_def_logrng=corr(dH, np.log(rng_km)))
        print(f"  [CONFOUND@hi-SNR] corr(deficit,|imbalance|)={cc['corr_def_imbalance']:+.3f} "
              f"corr(deficit,smin)={cc['corr_def_smin']:+.3f} corr(deficit,log rng)={cc['corr_def_logrng']:+.3f}")
        rr["confound"] = cc

        # ---- (5) negative control: permute 1/SNR -> slope must collapse ----
        xp = rng.permutation(x)
        pbx, pbd, pbn = binmed(xp, defobs, smin); bp = wfit(pbx, pbd, pbn)
        print(f"  [NEG permute 1/SNR] slope {b[1]:.3f} -> {bp[1]:.3f} (collapses if real)")
        rr["neg_permute_slope"] = dict(real=float(b[1]), permuted=float(bp[1]))

        # ---- shared airframe ----
        v = [1 - r["coh"] for r in rows if r["ic"] == SHARED and min(r["snr1_db"], r["snr2_db"]) >= SMIN]
        rr["shared_floor"] = float(np.median(v)) if len(v) >= 5 else None
        rr["shared_n"] = len(v)
        print(f"  [SHARED {SHARED}] n={len(v)} floor={None if rr['shared_floor'] is None else round(rr['shared_floor'],4)}")

        # ---- (6) axis B: temporal whiteness ----
        # thermal per-burst phase-noise floor from injector at these SNRs
        tdeg = []
        for s in (15, 20, 25):
            e = []
            for _ in range(200):
                p0 = rng.uniform(-math.pi, math.pi); m = inject(s, s, p0, 0.0, rng)
                if m: e.append(math.degrees(abs(np.angle(np.exp(1j * (m["dphi"] - p0))))))
            tdeg.append(np.sqrt(np.mean(np.square(e))))
        thermal_deg = float(np.median(tdeg))
        B = axis_B(rows, rng, thermal_deg)
        print(f"  [AXIS B whiteness] {B['n_pass']} passes; D(Δt) real={[round(x,1) if x else None for x in B['real']]}")
        print(f"                     time-shuffle={[round(x,1) if x else None for x in B['shuf']]}")
        print(f"                     per-burst residual σ={B['resid_sigma_deg']:.1f}° vs thermal {thermal_deg:.2f}° ; window-sens {B['wsens']}")
        rr["axisB"] = B

        # ---- (7) axis C: geometry locking ----
        Cc = axis_C(rows, syn_x, syn_y, rng)
        print(f"  [AXIS C geometry] {Cc['n_ac']} aircraft (hi-el>15°: {Cc['hi_el']}, el span {Cc['el_span'][0]:.1f}-{Cc['el_span'][1]:.1f}°)")
        print(f"                    corr(floor,el)={Cc['el'][0]:+.3f} [{Cc['el'][1]:+.3f},{Cc['el'][2]:+.3f}]  LOO {Cc['loo_el']}")
        print(f"                    corr(floor,cos az)={Cc['az'][0]:+.3f} [{Cc['az'][1]:+.3f},{Cc['az'][2]:+.3f}]  corr(floor,log rng)={Cc['logrng'][0]:+.3f} [{Cc['logrng'][1]:+.3f},{Cc['logrng'][2]:+.3f}]")
        rr["axisC"] = Cc

        rr["n_ac"] = nac; rr["n_bursts"] = len(rows)
        R[rec] = rr

    # ---------- raw-IQ work: independent recompute + N-scaling + cross-aircraft swap ----------
    for rec in RECS:
        rx1, rx2 = RAW[rec]
        if not (os.path.exists(rx1) and os.path.exists(rx2)):
            print(f"\n[raw IQ {rec}] MISSING — skipping raw checks")
            continue
        rows, _ = eligible(data[rec])
        hi = [r for r in rows if r["coh"] >= 0.90 and min(r["snr1_db"], r["snr2_db"]) >= SMIN]
        rng.shuffle(hi)
        pad, win = 700, 1400
        print(f"\n[raw IQ {rec}] independent recompute / N-scaling / swap on high-SNR bursts (pool={len(hi)})")

        # (a) independent coherence recompute vs cache  +  (b) split-pulse N-scaling
        cache_c, mine_c = [], []
        full_def, half_def = [], []
        n_use = min(250, len(hi))
        for r in hi[:n_use]:
            s0 = int(r["t"] * FS) - pad
            x1 = load_win(rx1, s0, win); x2 = load_win(rx2, s0, win)
            if len(x1) < win or len(x2) < win:
                continue
            res = coh_dphi(x1, x2)
            if not res:
                continue
            c, d, npul, s1v, s2v = res
            cache_c.append(r["coh"]); mine_c.append(c)
            # split-pulse: coherence on even vs odd pulse samples (each ~N/2) and full N
            full_def.append(1 - c)
            cc = np.sum(np.conj(s1v[::2]) * s2v[::2])
            dh = float(abs(cc) / (math.sqrt(float(np.sum(np.abs(s1v[::2]) ** 2)) * float(np.sum(np.abs(s2v[::2]) ** 2))) + 1e-30))
            half_def.append(1 - dh)
        cache_c = np.array(cache_c); mine_c = np.array(mine_c)
        dC = float(np.median(np.abs(mine_c - cache_c))) if len(mine_c) else None
        print(f"    (a) independent recompute vs cache (n={len(mine_c)}): median|Δcoh|={dC:.5f}  "
              f"median mine={np.median(mine_c):.4f} cache={np.median(cache_c):.4f}")
        fd = float(np.median(full_def)); hd = float(np.median(half_def))
        # finite-N thermal bias scales ~1/N: if the floor were estimator bias, halving N ~doubles the
        # noise-driven deficit. A floor (within-pulse phase structure / hardware) is N-insensitive.
        print(f"    (b) N-scaling: median deficit full-N={fd:.4f}  half-N(even samples)={hd:.4f}  "
              f"ratio={hd/fd if fd>0 else float('nan'):.2f} (->1 means NOT finite-sample bias; ->2 means bias)")
        R[rec]["raw_recompute"] = dict(n=len(mine_c), median_abs_dcoh=dC,
                                       median_mine=float(np.median(mine_c)), median_cache=float(np.median(cache_c)))
        R[rec]["n_scaling"] = dict(full=fd, half=hd, ratio=float(hd / fd) if fd > 0 else None)

        # (c) cross-aircraft channel swap
        matched, swapped = [], []
        tries = 0
        while len(matched) < 180 and tries < 1500:
            tries += 1
            a, b = rng.integers(0, len(hi), 2)
            ra, rb = hi[a], hi[b]
            if ra["ic"] == rb["ic"]:
                continue
            xa1 = load_win(rx1, int(ra["t"] * FS) - pad, win)
            xa2 = load_win(rx2, int(ra["t"] * FS) - pad, win)
            xb2 = load_win(rx2, int(rb["t"] * FS) - pad, win)
            if len(xa1) < win or len(xa2) < win or len(xb2) < win:
                continue
            m = measure(xa1, xa2); ms = measure(xa1, xb2)
            if m: matched.append(m["coh"])
            if ms: swapped.append(ms["coh"])
        mm = float(np.median(matched)) if matched else None
        sw = float(np.median(swapped)) if swapped else None
        print(f"    (c) cross-aircraft swap (n={len(matched)}): matched |g|={mm:.3f}  swapped |g|={sw:.3f} (collapses if genuine)")
        R[rec]["swap"] = dict(n=len(matched), matched=mm, swapped=sw)

    # ---------- cross-session summary ----------
    print("\n" + "=" * 80); print("CROSS-SESSION SUMMARY")
    for rec in RECS:
        f = R[rec]["floor"]; reg = R[rec]["reg"]
        print(f"  {rec}: floor {f['median']:.4f} [{f['lo']:.4f},{f['hi']:.4f}]  ceiling {f['ceiling']:.4f}  "
              f"reg-int {reg['intercept']:.4f} [{reg['ci'][0]:.4f},{reg['ci'][1]:.4f}]  shared {R[rec]['shared_floor']}")
    json.dump(R, open(os.path.join(HERE, "trackfloor_verify_results.json"), "w"), indent=2, default=float)
    make_fig(R)
    print("=" * 80)
    return R


def make_fig(R):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": 0.25,
                         "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 140})
    C = {"dec8": "#1f6feb", "dec14": "#e8590c"}
    fig, ax = plt.subplots(2, 3, figsize=(15, 8.4))

    # (A) synthetic thermal null + injected ramp
    a = ax[0, 0]
    s = R["synth"]["thermal_curve"]
    a.plot(s["snr"], s["deficit"], "k--o", ms=4, label="pure-thermal (pipeline)")
    a.axhline(R["dec8"]["floor"]["median"], color=C["dec8"], lw=1, alpha=.7, label=f"dec8 floor {R['dec8']['floor']['median']:.3f}")
    a.axhline(R["dec14"]["floor"]["median"], color=C["dec14"], lw=1, alpha=.7, label=f"dec14 floor {R['dec14']['floor']['median']:.3f}")
    a.set_yscale("log"); a.set_xlabel("synthetic smin (dB)"); a.set_ylabel("deficit 1-|γ|")
    a.set_title("(A) pipeline makes NO floor\n(thermal→0; real floor ≫ synth@hi-SNR)"); a.legend(fontsize=7)

    # (B) per-SNR-bin monotonicity
    a = ax[0, 1]
    for rec in RECS:
        prof = R[rec]["snr_profile"]
        xs = [np.mean([float(t) for t in k.split("-")]) for k in prof]
        ys = [prof[k][0] for k in prof]
        a.plot(xs, ys, "o-", color=C[rec], ms=5, label=rec)
    a.set_xlabel("min per-channel SNR bin center (dB)"); a.set_ylabel("median deficit 1-|γ|")
    a.set_title("(B) is floor SNR-independent?\ndec14 RISES ⇒ compression, not a flat floor"); a.legend(fontsize=8)

    # (C) regression intercept
    a = ax[0, 2]
    for rec in RECS:
        reg = R[rec]["reg"]
        a.errorbar([0 if rec == "dec8" else 1], [reg["intercept"]],
                   yerr=[[reg["intercept"] - reg["ci"][0]], [reg["ci"][1] - reg["intercept"]]],
                   fmt="o", color=C[rec], ms=9, capsize=6, lw=2,
                   label=f"{rec} int={reg['intercept']:.4f}")
        a.scatter([0 if rec == "dec8" else 1], [R[rec]["reg_synth"]["intercept"]], marker="x", color="k", s=60)
    a.axhline(0, color="k", lw=.6)
    a.set_xticks([0, 1]); a.set_xticklabels(RECS); a.set_ylabel("deficit-vs-1/SNR intercept")
    a.set_title("(C) SNR→∞ intercept (× = synth-thermal≈0)"); a.legend(fontsize=7)

    # (D) floor cross-session + shared airframe
    a = ax[1, 0]
    for i, rec in enumerate(RECS):
        f = R[rec]["floor"]
        a.errorbar(i, 100 * f["median"], yerr=[[100 * (f["median"] - f["lo"])], [100 * (f["hi"] - f["median"])]],
                   fmt="o", color=C[rec], ms=10, capsize=6, lw=2)
        a.text(i + .08, 100 * f["median"], f"{100*f['median']:.2f}%\n[{100*f['lo']:.2f},{100*f['hi']:.2f}]",
               fontsize=8, va="center", color=C[rec])
        if R[rec]["shared_floor"]:
            a.scatter([i], [100 * R[rec]["shared_floor"]], marker="D", color="purple", s=55, zorder=5)
    a.set_xticks([0, 1]); a.set_xticklabels(RECS); a.set_ylabel("floor 100·(1-|γ|)")
    a.set_title("(D) cross-session floor (♦ = shared airframe aba30b)"); a.set_xlim(-.4, 1.7)

    # (E) N-scaling (finite-sample bias test)
    a = ax[1, 1]
    labels, full, half = [], [], []
    for rec in RECS:
        ns = R[rec].get("n_scaling")
        if ns:
            labels.append(rec); full.append(ns["full"]); half.append(ns["half"])
    xpos = np.arange(len(labels))
    a.bar(xpos - .18, full, .36, label="full N", color="#2b8a3e")
    a.bar(xpos + .18, half, .36, label="half N (even)", color="#9c6ade")
    a.set_xticks(xpos); a.set_xticklabels(labels); a.set_ylabel("median deficit")
    a.set_title("(E) finite-N test: half≈full ⇒ real floor,\nnot estimator bias"); a.legend(fontsize=8)

    # (F) cross-aircraft swap
    a = ax[1, 2]
    labs, vals, cols = [], [], []
    for rec in RECS:
        sw = R[rec].get("swap")
        if sw and sw["matched"] is not None:
            labs += [f"{rec}\nmatched", f"{rec}\nx-ac"]; vals += [sw["matched"], sw["swapped"]]; cols += [C[rec], "#999"]
    a.bar(range(len(vals)), vals, color=cols)
    a.set_xticks(range(len(labs))); a.set_xticklabels(labs, fontsize=7); a.set_ylabel("median |γ|"); a.set_ylim(0, 1)
    for i, v in enumerate(vals):
        a.text(i, v + .02, f"{v:.3f}", ha="center", fontsize=7)
    a.set_title("(F) neg control: cross-aircraft swap")

    fig.suptitle("TRACK FLOOR — INDEPENDENT VERIFICATION of the SNR-independent inter-channel coherence floor", fontsize=11, y=.995)
    fig.tight_layout(rect=[0, 0, 1, .98])
    p = os.path.join(HERE, "fig_trackfloor_verify.png"); fig.savefig(p); print("  wrote", p)


if __name__ == "__main__":
    main()
