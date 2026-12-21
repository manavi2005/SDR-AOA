#!/usr/bin/env python3
"""
adsb_collision.py -- collision ablation: temporal-coherent demod vs spatial nulling vs both,
for recovering a weak VICTIM ADS-B burst overlapped by a stronger INTERFERER. Ground-truthed.

Why this is the sharp test (and different from the thermal ablation):
  For thermal noise the spatial tool is maximal-ratio COMBINING (boost victim SNR). For a
  co-channel COLLISION, MRC does NOT help -- it boosts the victim but the interferer combines
  too. The spatial tool for collisions is NULLING: zero-force the interferer's 2-channel
  signature (complex weight, amplitude+phase; adsb_separation.py mechanism). The temporal tool
  is coherent demod: project onto the victim's carrier phase, partially rejecting an interferer
  at a different carrier. This asks whether they recover COMPLEMENTARY victims.

Construction (realistic, ground-truthed):
  take two clean strong DF17 bursts from DIFFERENT aircraft -- a VICTIM (known bits, real 2-ch
  signature h_v and real carrier) and an INTERFERER (real signature h_i, real carrier). Overlay:
      Y1 = a_v + alpha * a_i + n1       (rx1)
      Y2 = b_v + alpha * b_i + n2       (rx2)
  alpha sets the interference-to-signal ratio (ISR). Light fixed thermal noise at victim SNR.
  Because victim and interferer are real distinct aircraft, they naturally differ in carrier
  AND in spatial signature -- exactly the two axes the two methods exploit.

Cells (decode the VICTIM, seeded at its known position):
  (1) single-ch NONcoh   -- decode Y1, magnitude            (no interference defense)
  (2) single-ch COHERENT -- decode Y1, carrier-phase        (temporal rejection of interferer)
  (3) spatial NULL + NC  -- y = Y2 - h_i*Y1 cancels interferer, then magnitude demod
  (4) spatial NULL + COH -- null then coherent demod        (spatial x temporal)
  (ref) MRC + NC         -- co-phase Y2 onto victim + sum, magnitude  (shows MRC != nulling)

h_i (interferer null weight) is taken from the interferer's OWN clean snippet = genie-aided true
spatial signature (upper bound on nulling; blind estimation from an interferer-only region would
be somewhat worse -- stated, not hidden). Repair OFF: isolates demod x combining. False CRC-pass
tracked (we know the victim's true bits). 0 expected without repair.
"""
import argparse, os, sys
import numpy as np
import pyModeS as pms
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adsb_ablation as A   # our own validated front-end (load, decode_pair, collect_refs, ...)

FS = A.FS


def on_mask(a):
    e = np.abs(a); return e > 0.5 * e.max()


def sig_ratio(a, b):
    """Complex LS channel ratio h mapping ch1->ch2 over the burst's on-samples (b ~ h*a)."""
    m = on_mask(a)
    return np.vdot(a[m], b[m]) / (np.vdot(a[m], a[m]) + 1e-12)


LABELS = {1: "single NONcoh", 2: "single COHERENT (genie victim)", 3: "NULL + NONcoh",
          4: "NULL + COHERENT", 5: "MRC + NONcoh (ref)"}

from scipy.signal import resample_poly


def _front(z_raw, pad=24):
    zr = np.concatenate([np.full(pad, z_raw[0], dtype=z_raw.dtype), z_raw])
    return resample_poly(zr, A.UP, A.DN)


def coh_params(av, pad=24):
    """Victim carrier + block-phase trajectory + timing, estimated from the CLEAN victim (genie).
    Symmetric to the genie interferer signature the null arm gets: both methods target the victim."""
    z = _front(av, pad); env = np.abs(z)
    st = A.lock(env, (A.MARGIN + pad) * A.UP); base = st + A.PRE
    ncb = np.zeros(112, int)
    for i in range(112):
        b0 = base + i * A.SPUS
        ncb[i] = 1 if env[b0:b0 + A.H].sum() > env[b0 + A.H:b0 + A.SPUS].sum() else 0
    on = []
    for s in A.PP:
        on += list(range(st + s, st + s + A.H))
    for i in range(112):
        b0 = base + i * A.SPUS
        on += (list(range(b0, b0 + A.H)) if ncb[i] else list(range(b0 + A.H, b0 + A.SPUS)))
    on = np.array(on); on = on[(on >= 0) & (on < len(z))]
    f = A.carrier_dd(z, on)
    zd = z * np.exp(-2j * np.pi * f * (np.arange(len(z)) / A.FS12))
    s0, s1 = base, base + 112 * A.SPUS; ed = np.linspace(s0, s1, A.NBLK + 1); phis = []
    for k in range(A.NBLK):
        sel = on[(on >= ed[k]) & (on < ed[k + 1])]
        phis.append(np.angle(np.sum(zd[sel])) if len(sel) else 0.0)
    return dict(base=base, f=f, phis=phis)


def coh_apply(z_raw, pr, pad=24):
    """Coherent-demod z_raw at the victim's genie timing/carrier/phase -> victim hex."""
    z = _front(z_raw, pad)
    zd = z * np.exp(-2j * np.pi * pr["f"] * (np.arange(len(z)) / A.FS12))
    base = pr["base"]; s0, s1 = base, base + 112 * A.SPUS; phis = pr["phis"]
    cb = np.zeros(112, int)
    for i in range(112):
        b0 = base + i * A.SPUS; k = min(A.NBLK - 1, int((b0 - s0) / (s1 - s0) * A.NBLK))
        prj = np.real(zd[b0:b0 + A.SPUS] * np.exp(-1j * phis[k]))
        cb[i] = 1 if prj[:A.H].sum() > prj[A.H:].sum() else 0
    return A.bits2hex(cb)


def five_cells(Yc, hi, hv, cohv):
    """Yc = (Y1, Y2) collision. Return dict cell->victim_hex. All arms target the VICTIM."""
    Y1, Y2 = Yc
    h1, _ = A.decode_pair(Y1)                       # (1) single-channel noncoherent (self-pilot)
    h2 = coh_apply(Y1, cohv)                         # (2) single-channel coherent, GENIE victim carrier/phase
    yn = Y2 - hi * Y1                                # spatial null of the interferer (genie signature)
    h3, h4 = A.decode_pair(yn)                       # (3) null + NC, (4) null + coherent (victim dominates post-null)
    ymrc = Y1 + np.conj(hv) * Y2                     # (5) maximal-ratio combine toward victim (ref: does NOT null)
    h5, _ = A.decode_pair(ymrc)
    return {1: h1, 2: h2, 3: h3, 4: h4, 5: h5}


def build_pairs(refs, stride=37):
    """Pair each victim with a different-ICAO interferer; keep real signatures + carriers."""
    pairs = []
    N = len(refs)
    for j, (av, bv, hxv, Sv) in enumerate(refs):
        av_icao = hxv[2:8]
        for d in range(1, N):
            ai, bi, hxi, Si = refs[(j + stride * d) % N]
            if hxi[2:8] != av_icao:
                break
        hv = sig_ratio(av, bv); hi = sig_ratio(ai, bi)
        cohv = coh_params(av)                         # genie victim carrier/phase for the coherent arm
        fv = A.carrier_dd(*_resamp_on(av)); fi = A.carrier_dd(*_resamp_on(ai))
        pairs.append(dict(av=av, bv=bv, hxv=hxv, Sv=Sv, ai=ai, bi=bi, Si=Si,
                          hv=hv, hi=hi, cohv=cohv, dcarrier=abs(fv - fi), dsig=abs(hv - hi)))
    return pairs


def _resamp_on(a):
    from scipy.signal import resample_poly
    z = resample_poly(a, A.UP, A.DN)
    env = np.abs(z); st = A.lock(env, A.MARGIN * A.UP); base = st + A.PRE
    tb = np.zeros(112, int)
    for i in range(112):
        b0 = base + i * A.SPUS
        tb[i] = 1 if env[b0:b0 + A.H].sum() > env[b0 + A.H:b0 + A.SPUS].sum() else 0
    on = []
    for s in A.PP:
        on += list(range(st + s, st + s + A.H))
    for i in range(112):
        b0 = base + i * A.SPUS
        on += (list(range(b0, b0 + A.H)) if tb[i] else list(range(b0 + A.H, b0 + A.SPUS)))
    on = np.array(on); on = on[(on >= 0) & (on < len(z))]
    return z, on


def sweep(pairs, isrs, snr_v=18.0, seed=0):
    rng = np.random.default_rng(seed)
    curves = {c: [] for c in (1, 2, 3, 4, 5)}
    fp = {c: 0 for c in (1, 2, 3, 4, 5)}
    succ = {}
    for isr in isrs:
        hit = {c: 0 for c in (1, 2, 3, 4, 5)}
        ok = {c: np.zeros(len(pairs), bool) for c in (1, 2, 3, 4, 5)}
        for j, P in enumerate(pairs):
            av, bv, ai, bi = P["av"], P["bv"], P["ai"], P["bi"]
            alpha = np.sqrt(10 ** (isr / 10) * P["Sv"] / (P["Si"] + 1e-12))
            sg = np.sqrt(P["Sv"] / (2 * 10 ** (snr_v / 10)))
            n1 = (rng.standard_normal(len(av)) + 1j * rng.standard_normal(len(av))) * sg
            n2 = (rng.standard_normal(len(bv)) + 1j * rng.standard_normal(len(bv))) * sg
            Y1 = av + alpha * ai + n1
            Y2 = bv + alpha * bi + n2
            cells = five_cells((Y1, Y2), P["hi"], P["hv"], P["cohv"])
            for c in (1, 2, 3, 4, 5):
                if cells[c] == P["hxv"]:
                    hit[c] += 1; ok[c][j] = True
                elif pms.crc(cells[c]) == 0:
                    fp[c] += 1
        for c in (1, 2, 3, 4, 5):
            curves[c].append(hit[c] / len(pairs))
        succ[isr] = ok
    return curves, fp, succ


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True); ap.add_argument("--rx2", required=True)
    ap.add_argument("--offset-s", type=float, default=40.0)
    ap.add_argument("--dur-s", type=float, default=25.0)
    ap.add_argument("--n-refs", type=int, default=120)
    ap.add_argument("--figdir", default="figures")
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    args = ap.parse_args()

    iq1, n0, nn = A.load_iq(args.rx1, args.offset_s, args.dur_s)
    iq2, _, _ = A.load_iq(args.rx2, args.offset_s, args.dur_s)
    df17 = A.dump1090_df17(args.rx1, n0, nn, args.scratch)
    refs = A.collect_refs(iq1, iq2, df17, args.n_refs)
    print(f"collected {len(refs)} clean reference bursts")
    pairs = build_pairs(refs)
    dcar = np.array([p["dcarrier"] for p in pairs]); dsig = np.array([p["dsig"] for p in pairs])
    print(f"victim/interferer separations: median carrier {np.median(dcar)/1e3:.0f} kHz, "
          f"median |h_v-h_i| {np.median(dsig):.2f}  (both methods need separation to work)")

    isrs = np.arange(-6, 21, 3.0)
    curves, fp, succ = sweep(pairs, isrs)
    print("\n=== victim recovery vs interference-to-signal ratio (ISR) ===")
    print("ISR dB |  (1)singNC  (2)singCOH  (3)nullNC  (4)nullCOH  (5)MRC-NC")
    for i, isr in enumerate(isrs):
        print(f"  {isr:+5.0f} |   {curves[1][i]:.2f}      {curves[2][i]:.2f}      "
              f"{curves[3][i]:.2f}     {curves[4][i]:.2f}     {curves[5][i]:.2f}")
    print(f"max false CRC-pass per cell: " + ", ".join(f"{LABELS[c]}={fp[c]}" for c in (1,2,3,4,5)))

    # overlap at a stressing ISR (interferer clearly stronger)
    isr_ov = 9.0
    S = succ[isr_ov]; n = len(pairs)
    print(f"\n=== complementarity at ISR = {isr_ov:+.0f} dB (victim weaker than interferer) ===")
    for c in (1, 2, 3, 4, 5):
        print(f"  {LABELS[c]:18s}: {S[c].sum()}/{n} victims recovered")
    print(f"  NULL adds over single-NC (3 vs 1): +{(S[3]&~S[1]).sum()} unique")
    print(f"  COHERENT adds over single-NC (2 vs 1): +{(S[2]&~S[1]).sum()} unique")
    print(f"  temporal(2) vs spatial-null(3): 2-not-3 {(S[2]&~S[3]).sum()}, 3-not-2 {(S[3]&~S[2]).sum()}, both {(S[2]&S[3]).sum()}")
    print(f"  NULL+COH (4) recovers {(S[4]&~(S[1]|S[2]|S[3])).sum()} that none of 1/2/3 do")
    print(f"  MRC (5) vs NULL (3): MRC {S[5].sum()}, NULL {S[3].sum()}  (MRC should NOT null a co-channel interferer)")

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    cols = {1: "#7f7f7f", 2: "#1f77b4", 3: "#2ca02c", 4: "#d62728", 5: "#9467bd"}
    mk = {1: "o-", 2: "s-", 3: "^-", 4: "D-", 5: "x--"}
    fig, ax = plt.subplots(figsize=(8.4, 5.6))
    for c in (1, 2, 3, 4, 5):
        ax.plot(isrs, curves[c], mk[c], color=cols[c], label=f"({c if c<5 else 'ref'}) {LABELS[c]}")
    ax.set_xlabel("interference-to-signal ratio ISR (dB) — higher = interferer stronger")
    ax.set_ylabel("victim recovery fraction")
    ax.set_title("Collision ablation: spatial nulling vs coherent demod (2.4 MSPS, real victim+interferer)\n"
                 "nulling carries collisions; MRC does not; coherent alone gives modest ISR tolerance",
                 fontsize=10.5, fontweight="bold")
    ax.grid(alpha=.3); ax.legend(loc="upper right", fontsize=9); ax.set_ylim(-.02, 1.02)
    ax.text(0.02, 0.03, "genie-aided interferer signature (null upper bound)\nrepair OFF; victim SNR 18 dB; full-overlap worst case",
            transform=ax.transAxes, va="bottom", fontsize=8, bbox=dict(boxstyle="round", fc="#fff3cd", ec="#d4a017"))
    os.makedirs(args.figdir, exist_ok=True)
    out = os.path.join(args.figdir, "collision_ablation.png")
    fig.tight_layout(); fig.savefig(out, dpi=130, facecolor="white"); print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
