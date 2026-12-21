#!/usr/bin/env python3
"""
adsb_gapfill.py -- the dropout-tail probe: the ONE place frame recovery can add real information.

An INTERIOR gap = an aircraft X decoded by the fair baseline BEFORE and AFTER a long silence, so X was
in range the whole time but undecoded for a stretch where it moved km (not superseded by redundancy).
During X's gap we search the raw IQ for X's weak frames, pruning the search to X's PREDICTED carrier
(fingerprint) -- which is exactly what lets us afford to look at weak candidates for a SPECIFIC aircraft.

Per top interior gap [t0,t1] of aircraft X (predicted carrier fp_X from its decoded frames):
  detect preambles in the gap IQ -> keep candidates with carrier energy near fp_X -> coherent MRC,
  derotate to fp_X, soft-decode flips=0 -> accept CRC-valid DF17 with ICAO==X and NOT in baseline.
Validation: seeded-ICAO gate (decoded addr == X -> chance ~2^-48) + position continuity with X's
interpolated track where the frame carries position. Control: identical search at a WRONG (shuffled)
carrier -> false-discovery floor. flips=0 only.
"""
import argparse, os, sys, pickle
import numpy as np
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adsb_ablation as A
import adsb_softdecode as sd
import adsb_weakframe as wf
import pyModeS as pms

FS = A.FS


def valid17(hx):
    return len(hx) == 28 and pms.df(hx) == 17 and pms.crc(hx) == 0


def carrier_energy(a, f):
    t = np.arange(len(a)) / FS
    return np.abs(np.sum(a * np.exp(-2j * np.pi * f * t)))


def baseline_times(rx1, rx2, n0, nn, scratch):
    """Per-ICAO baseline DF17 frame times (both channels, --fix-2bit) + the hex set + positions."""
    times = defaultdict(list); Hu = set()
    for path in (rx1, rx2):
        for si, hx in A.dump1090_df17(path, n0, nn, scratch):
            if valid17(hx):
                Hu.add(hx); times[hx[2:8]].append(si / FS)
    return times, Hu


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True); ap.add_argument("--rx2", required=True)
    ap.add_argument("--dur-s", type=float, default=288.0)   # full capture to catch long gaps
    ap.add_argument("--gap-s", type=float, default=30.0)
    ap.add_argument("--topk", type=int, default=12)
    ap.add_argument("--figdir", default="figures")
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    args = ap.parse_args()

    ct = pickle.load(open(os.path.join(args.scratch, "carriertrack.pkl"), "rb"))
    cf_by = defaultdict(list)
    for ic, t, cf, S in ct["frames"]:
        cf_by[ic].append(cf)
    fpred = {ic: float(np.median(v)) for ic, v in cf_by.items() if len(v) >= 8}
    cache = pickle.load(open(os.path.join(args.scratch, "berserk_cache.pkl"), "rb"))["msgs"]
    pos = defaultdict(list)
    for mm in cache:
        if mm.get("lat") is not None:
            pos[mm["ic"]].append((mm["t"], mm["lat"], mm["lon"]))

    n0 = 0; nn = int(args.dur_s * FS)
    times, Hu = baseline_times(args.rx1, args.rx2, n0, nn, args.scratch)
    print(f"baseline {len(Hu)} DF17 / {len(times)} aircraft")

    # interior gaps: aircraft with a fingerprint, decoded before+after a >gap-s silence
    gaps = []
    for ic, ts in times.items():
        if ic not in fpred or len(ts) < 4:
            continue
        ts = np.sort(ts)
        for i in range(len(ts) - 1):
            g = ts[i + 1] - ts[i]
            if g > args.gap_s:
                gaps.append((g, ic, ts[i], ts[i + 1]))
    gaps.sort(reverse=True)
    gaps = gaps[:args.topk]
    print(f"probing top {len(gaps)} interior gaps (> {args.gap_s:.0f} s)\n")

    ics = sorted(fpred); fsv = [fpred[i] for i in ics]
    shuffle = {ics[i]: fsv[(i + len(ics) // 2) % len(ics)] for i in range(len(ics))}

    ph330 = np.arange(330) / FS
    eref = np.exp(-2j * np.pi * (0.0) * ph330)  # placeholder

    def process(iq1, iq2, fp, fw, base_t, capN=300):
        """Detect, VECTORIZED-prune to carrier fp, decode top-N by fp-energy. Return (found, nctrl, nx)."""
        pk = wf.detect_preambles(iq1, iq2, pct=99.0)
        s = pk - sd.MARGIN
        ok = (s >= 0) & (s + 330 <= len(iq1))
        s = s[ok]; pk = pk[ok]
        if len(s) == 0:
            return [], 0, 0
        idx = s[:, None] + np.arange(330)[None, :]
        Amat = iq1[idx]                                   # (Ncand, 330)
        e_fp = np.abs(Amat @ np.exp(-2j * np.pi * fp * ph330))
        e_fw = np.abs(Amat @ np.exp(-2j * np.pi * fw * ph330))
        e_off = np.abs(Amat @ np.exp(-2j * np.pi * (fp + 3e5) * ph330))

        def harvest(e_sel):
            sel = np.where(e_sel > 1.6 * e_off)[0]
            sel = sel[np.argsort(e_sel[sel])[::-1][:capN]]
            out = []
            for j in sel:
                a = iq1[s[j]:s[j] + 330]; b = iq2[s[j]:s[j] + 330]
                dphi = wf.cophase(a, b); base = a + np.exp(-1j * dphi) * b
                for hx in A.decode_pair(base):            # decode_pair self-locks the carrier
                    if valid17(hx) and pms.icao(hx) == ic and hx not in Hu:
                        out.append((base_t + pk[j] / FS, hx))
            return out, len(sel)
        # REAL: candidates pruned to X's fingerprint carrier. CONTROL: pruned to a WRONG aircraft's carrier.
        found, nx = harvest(e_fp)
        ctrl_hits, _ = harvest(e_fw)
        return found, len(ctrl_hits), nx

    fills = []; ctrl = 0; tot_cand = 0; tot_xcells = 0; rec_pos = defaultdict(list)
    for g, ic, t0, t1 in gaps:
        fp = fpred[ic]; fw = shuffle[ic]
        found = []
        cs = t0
        while cs < t1:                                     # chunk long gaps (bounded detect + RAM)
            ce = min(cs + 40.0, t1)
            o = max(0.0, cs - 0.3); dur = (ce - cs) + 0.6
            iq1, _, _, _ = sd.load_iq(args.rx1, o, dur)
            iq2, _, _, _ = sd.load_iq(args.rx2, o, dur)
            f, nc, nx = process(iq1, iq2, fp, fw, o)
            found += f; ctrl += nc; tot_xcells += nx
            cs = ce
        uniq = {hx: tt for tt, hx in found}
        # position continuity: recovered position must match the INTERPOLATED track at the frame's time
        pb = [r for r in pos.get(ic, []) if r[0] <= t0 + 1]
        pa = [r for r in pos.get(ic, []) if r[0] >= t1 - 1]
        cont = 0
        if pb and pa:
            b0 = max(pb, key=lambda r: r[0]); a0 = min(pa, key=lambda r: r[0])
            for hx in uniq:
                try:
                    if not (9 <= pms.adsb.typecode(hx) <= 18):
                        continue
                    la, lo = pms.adsb.position_with_ref(hx, b0[1], b0[2])
                    frac = (uniq[hx] - b0[0]) / max(a0[0] - b0[0], 1e-6)
                    ila = b0[1] + frac * (a0[1] - b0[1]); ilo = b0[2] + frac * (a0[2] - b0[2])
                    dN = (la - ila) * 111320; dE = (lo - ilo) * 111320 * np.cos(np.radians(41.88))
                    if np.hypot(dN, dE) < 10e3:            # within 10 km of the interpolated track
                        cont += 1
                        rec_pos[ic].append((uniq[hx], la, lo))
                except Exception:
                    pass
        fills.append((ic, g, len(uniq), cont))
        print(f"  {ic}: gap {g:5.1f}s  -> {len(uniq):2d} flips=0 DF17 recovered (ICAO=={ic}), {cont} position-continuous")

    nrec = sum(f[2] for f in fills)
    print(f"\nTOTAL gap-fill recoveries (flips=0, seeded ICAO, not in baseline): {nrec}")
    print(f"shuffled-carrier control recoveries: {ctrl}  <- false-discovery floor")
    print(f"(decoded {tot_xcells} carrier-pruned X-candidates across the gaps)")
    pickle.dump(dict(fills=fills, ctrl=ctrl, rec_pos={k: v for k, v in rec_pos.items()}),
                open(os.path.join(args.scratch, "gapfill.pkl"), "wb"))

    # figure: the best gap-fill aircraft -- baseline range(t) with the hole, recoveries filling it
    LAT, LON = 41.8825, -87.6441
    def rng_km(la, lo):
        dN = (la - LAT) * 111.32; dE = (lo - LON) * 111.32 * np.cos(np.radians(LAT))
        return np.hypot(dN, dE)
    best = max(rec_pos, key=lambda k: len(rec_pos[k])) if rec_pos else None
    if best:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        bl = sorted((t, rng_km(la, lo)) for t, la, lo in pos.get(best, []))
        rc = sorted((t, rng_km(la, lo)) for t, la, lo in rec_pos[best])
        fig, ax = plt.subplots(figsize=(9, 5))
        if bl:
            ax.plot([x[0] for x in bl], [x[1] for x in bl], "o", ms=5, color="#1f77b4",
                    label=f"dump1090 baseline positions ({len(bl)})")
        ax.plot([x[0] for x in rc], [x[1] for x in rc], "*", ms=9, color="#d62728",
                label=f"fingerprint-guided coherent recoveries ({len(rc)}, on-track)")
        gaps_b = [(g, t0, t1) for g, ic, t0, t1 in gaps if ic == best]
        for gg, t0, t1 in gaps_b:
            ax.axvspan(t0, t1, color="#ffe0b2", alpha=0.5)
        ax.set_xlabel("time (s)"); ax.set_ylabel("slant range to receiver (km)")
        ax.set_title(f"Dropout-tail gap fill: aircraft {best}\n"
                     f"coherent recovery fills baseline silences (shaded) with real on-track frames; "
                     f"wrong-carrier control = {ctrl}", fontsize=10.5, fontweight="bold")
        ax.legend(fontsize=9); ax.grid(alpha=.3)
        out = os.path.join(args.figdir if hasattr(args, 'figdir') else "figures", "dropout_tail_fill.png")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        fig.tight_layout(); fig.savefig(out, dpi=130, facecolor="white"); print(f"saved {out}")


if __name__ == "__main__":
    main()
