#!/usr/bin/env python3
"""
adsb_sic2chan.py -- can DECISION-DIRECTED 2-channel SIC beat the blind-nulling wall?

The multipass negative localized the limiter to blind co-channel NULLING: genie-null (true interferer
signature) recovered 59% of masked victims at ISR 0, blind-null (signature estimated from the collided
burst) ~0%. But once the dominant DECODES we know its exact bits, so we can RECONSTRUCT its waveform and
CANCEL it on BOTH channels (SIC) instead of blind-nulling -- which (a) uses the dominant's known pulse
pattern to estimate its per-channel complex gain cleanly, and (b) leaves the victim on BOTH channels for
MRC diversity (nulling collapses to one channel). This tests whether the wall is beatable on 2 channels.

Positive control (synthetic masked victim, both arms seed the victim at its FINGERPRINT carrier):
  blind-null   : resid = Y2 - sig_ratio(Y1,Y2)*Y1        (signature from the collision -- the failing method)
  genie-null   : resid = Y2 - sig_ratio(ad,bd)*Y1        (true interferer signature -- upper bound on nulling)
  SIC-bits     : reconstruct dominant from its DECODED BITS (coverage envelope x carrier), LS-fit per-channel
                 gain, subtract from both channels, then coherent-MRC the residual  (realistic, decision-directed)
  SIC-perfect  : subtract the TRUE scaled dominant burst from both channels, then MRC  (perfect-cancel bound)
Reuses adsb_sic.py reconstruction. flips=0, exact-victim-hex match only.
"""
import argparse, os, sys, pickle
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adsb_ablation as A
import adsb_sic as sic
from adsb_collision import sig_ratio
import pyModeS as pms

FS = A.FS


def valid_is(hx, hxv):
    return len(hx) == 28 and pms.df(hx) == 17 and pms.crc(hx) == 0 and hx == hxv


def cophase(a, b):
    e = np.abs(a); m = e > 0.5 * e.max()
    return np.angle(np.sum(b[m] * np.conj(a[m]))) if m.any() else 0.0


def find_dom_p0(Y1):
    ea = np.abs(Y1)
    corr = np.correlate(ea, sic.TMPL, "valid")
    pk = int(np.argmax(corr))
    if 1 <= pk < len(corr) - 1:
        y0, y1, y2 = corr[pk - 1], corr[pk], corr[pk + 1]; den = y0 - 2 * y1 + y2
        return pk + (0.5 * (y0 - y2) / den if den else 0.0)
    return float(pk)


def sic_bits(Y1, Y2, hxd):
    """Reconstruct the dominant (hxd) from its bits and cancel it on both channels."""
    p0f = find_dom_p0(Y1)
    K = int(round(120 * sic.SPU)) + 4
    k0, kk, cov = sic.coverage(p0f, hxd, K)
    r1, r2 = Y1.copy(), Y2.copy()
    if k0 < 0 or k0 + K > len(Y1):
        return r1, r2
    seg1 = Y1[k0:k0 + K]; seg2 = Y2[k0:k0 + K]
    f0 = sic.carrier(seg1)
    s = cov * np.exp(1j * 2 * np.pi * f0 * (kk / FS)); on = cov > 0.05
    if on.sum() < 8:
        return r1, r2
    den = np.sum(np.abs(s[on]) ** 2) + 1e-12
    g1 = np.sum(seg1[on] * np.conj(s[on])) / den
    g2 = np.sum(seg2[on] * np.conj(s[on])) / den
    r1[k0:k0 + K] = seg1 - g1 * s; r2[k0:k0 + K] = seg2 - g2 * s
    return r1, r2


def _shift(a, d):
    out = np.zeros_like(a)
    if d >= 0:
        out[d:] = a[:len(a) - d]
    else:
        out[:len(a) + d] = a[-d:]
    return out


def sic_fir(Y1, Y2, hxd, taps=7):
    """Cancel the dominant with a short per-channel complex FIR (pulse shape + timing + linear
    distortion), fit by LS on the dominant's on-samples -- a better reconstruction than a scalar gain."""
    p0f = find_dom_p0(Y1)
    K = int(round(120 * sic.SPU)) + 4
    k0, kk, cov = sic.coverage(p0f, hxd, K)
    r1, r2 = Y1.copy(), Y2.copy()
    if k0 < 0 or k0 + K > len(Y1):
        return r1, r2
    seg1 = Y1[k0:k0 + K]; seg2 = Y2[k0:k0 + K]
    f0 = sic.carrier(seg1)
    s = cov * np.exp(1j * 2 * np.pi * f0 * (kk / FS)); on = cov > 0.05
    if on.sum() < max(12, taps + 2):
        return r1, r2
    half = taps // 2
    M = np.stack([_shift(s, d) for d in range(-half, half + 1)], axis=1)   # K x taps
    Mon = M[on]
    g1, *_ = np.linalg.lstsq(Mon, seg1[on], rcond=None)
    g2, *_ = np.linalg.lstsq(Mon, seg2[on], rcond=None)
    r1[k0:k0 + K] = seg1 - M @ g1; r2[k0:k0 + K] = seg2 - M @ g2
    return r1, r2


def sic_block(Y1, Y2, hxd, nblk=14):
    """Cancel the dominant with per-BLOCK complex gain (tracks its intra-burst carrier phase wander)."""
    p0f = find_dom_p0(Y1)
    K = int(round(120 * sic.SPU)) + 4
    k0, kk, cov = sic.coverage(p0f, hxd, K)
    r1, r2 = Y1.copy(), Y2.copy()
    if k0 < 0 or k0 + K > len(Y1):
        return r1, r2
    seg1 = Y1[k0:k0 + K]; seg2 = Y2[k0:k0 + K]
    f0 = sic.carrier(seg1)
    s = cov * np.exp(1j * 2 * np.pi * f0 * (kk / FS)); on = cov > 0.05
    if on.sum() < 12:
        return r1, r2
    rec1 = np.zeros(K, complex); rec2 = np.zeros(K, complex)
    ed = np.linspace(0, K, nblk + 1).astype(int)
    for b in range(nblk):
        blk = np.zeros(K, bool); blk[ed[b]:ed[b + 1]] = True
        sel = blk & on
        if sel.sum() < 2:
            continue
        den = np.sum(np.abs(s[sel]) ** 2) + 1e-12
        g1 = np.sum(seg1[sel] * np.conj(s[sel])) / den
        g2 = np.sum(seg2[sel] * np.conj(s[sel])) / den
        rec1[blk] = g1 * s[blk]; rec2[blk] = g2 * s[blk]
    r1[k0:k0 + K] = seg1 - rec1; r2[k0:k0 + K] = seg2 - rec2
    return r1, r2


def recover_mrc(r1, r2, fp, hxv):
    """Coherent-MRC the residual, derotate to the victim fingerprint, decode -> exact-victim?"""
    dphi = cophase(r1, r2); comb = r1 + np.exp(-1j * dphi) * r2
    comb = comb * np.exp(-2j * np.pi * fp * np.arange(len(comb)) / FS)
    return any(valid_is(hx, hxv) for hx in A.decode_pair(comb))


def recover_null(resid, fp, hxv):
    rr = resid * np.exp(-2j * np.pi * fp * np.arange(len(resid)) / FS)
    return any(valid_is(hx, hxv) for hx in A.decode_pair(rr))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True); ap.add_argument("--rx2", required=True)
    ap.add_argument("--offset-s", type=float, default=0.0); ap.add_argument("--dur-s", type=float, default=60.0)
    ap.add_argument("--figdir", default="figures")
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    args = ap.parse_args()

    ct = pickle.load(open(os.path.join(args.scratch, "carriertrack.pkl"), "rb"))
    from collections import defaultdict
    cf_by = defaultdict(list)
    for ic, t, cf, S in ct["frames"]:
        cf_by[ic].append(cf)
    fpred = {ic: float(np.median(v)) for ic, v in cf_by.items() if len(v) >= 8}

    n0 = int(args.offset_s * FS); nn = int(args.dur_s * FS)
    iq1, _, _, _ = __import__("adsb_softdecode").load_iq(args.rx1, args.offset_s, args.dur_s)
    iq2, _, _, _ = __import__("adsb_softdecode").load_iq(args.rx2, args.offset_s, args.dur_s)
    refs = A.collect_refs(iq1, iq2, A.dump1090_df17(args.rx1, n0, nn, args.scratch), 200)
    vr = [(a, b, hx, S) for (a, b, hx, S) in refs if hx[2:8] in fpred]
    print(f"{len(vr)} victim-candidate refs with a fingerprint")

    isrs = [0.0, 3.0, 6.0, 9.0, 12.0]
    res = {k: [] for k in ("blind", "genie", "sicbits", "sicfir", "sicblk", "sicperf")}
    for isr in isrs:
        cnt = {k: 0 for k in res}; tot = 0
        for j, (av, bv, hxv, Sv) in enumerate(vr[:60]):
            ad, bd, hxd, Sd = vr[(j + 30) % len(vr)]
            if hxd[2:8] == hxv[2:8]:
                continue
            tot += 1
            alpha = np.sqrt(10 ** (isr / 10) * Sv / (Sd + 1e-12))
            Y1 = av + alpha * ad; Y2 = bv + alpha * bd
            fp = fpred[hxv[2:8]]
            # nulling arms
            hb = sig_ratio(Y1, Y2); cnt["blind"] += recover_null(Y2 - hb * Y1, fp, hxv)
            hg = sig_ratio(ad, bd); cnt["genie"] += recover_null(Y2 - hg * Y1, fp, hxv)
            # SIC arms
            r1, r2 = sic_bits(Y1, Y2, hxd); cnt["sicbits"] += recover_mrc(r1, r2, fp, hxv)
            f1, f2 = sic_fir(Y1, Y2, hxd); cnt["sicfir"] += recover_mrc(f1, f2, fp, hxv)
            b1, b2 = sic_block(Y1, Y2, hxd); cnt["sicblk"] += recover_mrc(b1, b2, fp, hxv)
            cnt["sicperf"] += recover_mrc(Y1 - alpha * ad, Y2 - alpha * bd, fp, hxv)
        for k in res:
            res[k].append(cnt[k] / max(tot, 1))
        print(f"ISR +{isr:4.0f} dB  (n={tot}):  blind {cnt['blind']:2d} | genie-null {cnt['genie']:2d} | "
              f"SIC-scalar {cnt['sicbits']:2d} | SIC-FIR {cnt['sicfir']:2d} | SIC-block {cnt['sicblk']:2d} | perfect {cnt['sicperf']:2d}")

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8.2, 5.3))
    sty = {"blind": ("o-", "#d62728", "blind null (sig from collision)"),
           "genie": ("s-", "#7f7f7f", "genie null (true interferer sig)"),
           "sicbits": ("D-", "#ff7f0e", "SIC scalar-gain + MRC (realistic)"),
           "sicfir": ("v-", "#8c564b", "SIC per-channel FIR + MRC (realistic)"),
           "sicblk": ("v-", "#2ca02c", "SIC block-phase-tracked + MRC (realistic)"),
           "sicperf": ("^--", "#1f77b4", "perfect SIC + MRC (upper bound)")}
    for k, (m, c, lab) in sty.items():
        ax.plot(isrs, [100 * x for x in res[k]], m, color=c, label=lab)
    ax.set_xlabel("interference-to-signal ratio (dB)"); ax.set_ylabel("masked victim recovered (%)")
    ax.set_ylim(-2, 75); ax.grid(alpha=.3); ax.legend(fontsize=9)
    ax.set_title("Decision-directed 2-channel SIC vs the blind-nulling wall\n"
                 "(synthetic masked victim, seeded at fingerprint carrier, flips=0)", fontsize=10.5, fontweight="bold")
    os.makedirs(args.figdir, exist_ok=True)
    out = os.path.join(args.figdir, "sic_2channel.png")
    fig.tight_layout(); fig.savefig(out, dpi=130, facecolor="white"); print(f"saved {out}")
    pickle.dump(dict(isrs=isrs, res=res), open(os.path.join(args.scratch, "sic2chan.pkl"), "wb"))


if __name__ == "__main__":
    main()
