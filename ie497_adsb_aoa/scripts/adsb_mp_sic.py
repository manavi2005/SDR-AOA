#!/usr/bin/env python3
"""
adsb_mp_sic.py -- real-data payoff: does decision-directed SIC-FIR cancellation (which beat blind
nulling in the positive control) recover any GENUINELY-NEW masked DF17 on the real Dec-14 capture?

At each dump1090-decoded STRONG burst (dominant, known bits), reconstruct+cancel it on BOTH channels
with a per-channel FIR, then MRC the residual and search at each active aircraft's PREDICTED carrier
for a masked victim. Accept only flips=0 CRC-valid DF17 whose decoded ICAO == the seeding aircraft
(seeded gate ~2^-48) and that is NOT in the dump1090 2ch --fix-2bit baseline. Shuffled-fingerprint
control = false-discovery floor. (Blind nulling got 0 new here; this is the SIC version.)
"""
import argparse, os, sys, pickle
import numpy as np
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adsb_ablation as A
import adsb_softdecode as sd
import adsb_weakframe as wf
import adsb_sic as sic
from adsb_sic2chan import _shift, cophase
import pyModeS as pms

FS = A.FS
GRID = np.arange(-6e5, 6e5, 3e3)
QTHR = 12.0


def valid17(hx):
    return len(hx) == 28 and pms.df(hx) == 17 and pms.crc(hx) == 0


def sic_cancel_inplace(rc1, rc2, si, domhex, taps=7):
    """FIR-reconstruct the dominant (domhex) at si and subtract from rc1,rc2 in place. Return p0f."""
    ea = np.abs(rc1); p0f = sic.align_frac(ea, si)
    if p0f is None:
        return None
    K = int(round(120 * sic.SPU)) + 4
    k0, kk, cov = sic.coverage(p0f, domhex, K)
    if k0 < 0 or k0 + K > len(rc1):
        return None
    seg1 = rc1[k0:k0 + K]; seg2 = rc2[k0:k0 + K]
    f0 = sic.carrier(seg1)
    s = cov * np.exp(1j * 2 * np.pi * f0 * (kk / FS)); on = cov > 0.05
    if on.sum() < max(14, taps + 2):
        return p0f
    half = taps // 2
    M = np.stack([_shift(s, d) for d in range(-half, half + 1)], axis=1); Mon = M[on]
    g1, *_ = np.linalg.lstsq(Mon, seg1[on], rcond=None)
    g2, *_ = np.linalg.lstsq(Mon, seg2[on], rcond=None)
    rc1[k0:k0 + K] = seg1 - M @ g1; rc2[k0:k0 + K] = seg2 - M @ g2
    return p0f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True); ap.add_argument("--rx2", required=True)
    ap.add_argument("--offset-s", type=float, default=0.0); ap.add_argument("--dur-s", type=float, default=60.0)
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    args = ap.parse_args()

    ct = pickle.load(open(os.path.join(args.scratch, "carriertrack.pkl"), "rb"))
    cf_by = defaultdict(list)
    for ic, t, cf, S in ct["frames"]:
        cf_by[ic].append(cf)
    fpred = {ic: float(np.median(v)) for ic, v in cf_by.items() if len(v) >= 8}

    n0 = int(args.offset_s * FS); nn = int(args.dur_s * FS)
    iq1, _, _, _ = sd.load_iq(args.rx1, args.offset_s, args.dur_s)
    iq2, _, _, _ = sd.load_iq(args.rx2, args.offset_s, args.dur_s)
    Hu = wf.dump1090_df17_set(args.rx1, n0, nn, args.scratch, True)[0] | wf.dump1090_df17_set(args.rx2, n0, nn, args.scratch, True)[0]
    ICu = {h[2:8] for h in Hu}
    active = {ic: f for ic, f in fpred.items() if ic in ICu}
    ics = sorted(active); fsv = [active[i] for i in ics]
    shuffled = {ics[i]: fsv[(i + len(ics) // 2) % len(ics)] for i in range(len(ics))}
    print(f"baseline {len(Hu)} DF17 / {len(ICu)} aircraft; {len(active)} with fingerprints")

    # dominant burst locations (both channels), with known hex
    locs = {}
    for si, hx in A.dump1090_df17(args.rx1, n0, nn, args.scratch) + A.dump1090_df17(args.rx2, n0, nn, args.scratch):
        if valid17(hx):
            locs[si // 20] = (si, hx)          # dedup ~8 us
    locs = list(locs.values())
    print(f"{len(locs)} decoded dominant burst locations")

    E = np.exp(-2j * np.pi * np.outer(GRID, np.arange(330) / FS))
    t330 = np.arange(330) / FS
    M3, CTRL = {}, {}
    opp = 0; dec_any = 0

    def search(rc1, rc2, p0f, cmap, dom_ic, store, tally=False):
        nonlocal opp, dec_any
        kd = int(round(p0f)) - sd.MARGIN
        if kd < 0 or kd + 330 > len(rc1):
            return
        a = rc1[kd:kd + 330]; b = rc2[kd:kd + 330]
        dphi = cophase(a, b); rc = a + np.exp(-1j * dphi) * b
        P = np.abs(E @ rc) ** 2; P = P / (np.median(P) + 1e-12)
        cells = []
        for ic, fp in cmap.items():
            if ic == dom_ic:
                continue
            k = int(np.argmin(np.abs(GRID - fp)))
            if P[k] >= QTHR:
                cells.append((P[k], ic, fp))
        if tally:
            opp += len(cells)
        for _, ic, fp in sorted(cells, reverse=True)[:3]:
            rr = rc * np.exp(-2j * np.pi * fp * t330)
            for hx in A.decode_pair(rr):
                if valid17(hx):
                    if tally:
                        dec_any += 1
                    if pms.icao(hx) == ic and hx not in Hu:
                        store[hx] = ic

    for i, (si, domhex) in enumerate(locs):
        if i % 500 == 0:
            print(f"  ...loc {i}/{len(locs)}  M3={len(M3)} ctrl={len(CTRL)}", flush=True)
        # work on a local slice around si (one dominant at a time)
        lo = max(0, si - 400); hi = min(len(iq1), si + 400)
        seg1 = iq1[lo:hi].copy(); seg2 = iq2[lo:hi].copy()
        p0f = sic_cancel_inplace(seg1, seg2, si - lo, domhex)
        if p0f is None:
            continue
        dom_ic = pms.icao(domhex)
        search(seg1, seg2, p0f, active, dom_ic, M3, tally=True)
        search(seg1, seg2, p0f, shuffled, dom_ic, CTRL)

    print(f"\nmasked-aircraft opportunities (residual energy at a known carrier): {opp}; decoded any valid DF17: {dec_any}")
    print(f"SIC-FIR masked recoveries (seeded-gate, flips=0, not in baseline): {len(M3)}")
    print(f"shuffled-fingerprint control: {len(CTRL)}  <- false-discovery floor")
    if M3:
        from collections import Counter
        print("recovered masked aircraft:", dict(Counter(M3.values()).most_common(10)))
    pickle.dump(dict(M3=M3, CTRL=CTRL, opp=opp, dec_any=dec_any, n_locs=len(locs)),
                open(os.path.join(args.scratch, "mp_sic.pkl"), "wb"))


if __name__ == "__main__":
    main()
