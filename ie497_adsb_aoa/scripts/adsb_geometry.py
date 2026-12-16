#!/usr/bin/env python3
"""
adsb_geometry.py -- Experiment 4 + 5 on a coherent two-channel ADS-B capture.

Exp 4 (reproduce the reference): for each aircraft, decode its CPR position,
compute the geometric inter-antenna phase expected from (receiver site, antenna
baseline, aircraft az/el), fit the single constant hardware offset, and overlay
it on the measured RX2-RX1 phase.

Exp 5 (he suggested but hasn't done): don't ASSUME the baseline -- SOLVE for it.
Using many aircraft at many bearings, jointly least-squares fit the baseline
vector (dE, dN) and the hardware offset to all measured phases. A self-calibrating
array: the aircraft calibrate the antenna geometry.

Captures are SC16Q11, 2.4 MSPS, 1090 MHz. Phase is RELATIVE/UNCALIBRATED. Read-only.
"""
import argparse
import os
import subprocess
from collections import defaultdict
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pyModeS as pms

FS = 2.4e6
C = 299792458.0
LAM = C / 1090e6
DUMP = "/opt/homebrew/opt/dump1090-fa/bin/dump1090"
SPU = FS / 1e6


def _tmpl():
    L = int(round(8 * SPU)); t = np.zeros(L)
    for a, b in [(0, .5), (1, 1.5), (3.5, 4), (4.5, 5)]:
        t[int(round(a * SPU)):int(round(b * SPU))] = 1.0
    t -= t.mean(); t /= np.linalg.norm(t) + 1e-9
    return t
TMPL = _tmpl()


def load_sc16(path, n, off):
    v = np.fromfile(path, dtype="<i2", count=n * 2, offset=off * 4)
    return (v[0::2].astype(np.float32) + 1j * v[1::2].astype(np.float32)) / 2048.0


def decode(rx1, off, n, scratch):
    chunk = os.path.join(scratch, "g.sc16")
    np.fromfile(rx1, dtype="<i2", count=n * 2, offset=off * 4).tofile(chunk)
    out = subprocess.run([DUMP, "--ifile", chunk, "--iformat", "SC16Q11", "--raw", "--mlat"],
                         capture_output=True, text=True).stdout
    os.remove(chunk)
    return [(int(ln[1:13], 16) // 5, ln[13:-1]) for ln in out.splitlines()
            if ln.startswith("@") and ln.endswith(";") and len(ln) == 42]


def measure_phase(rx1, rx2, ea, sidx, ts_off=-196, search=60):
    c = sidx + ts_off; w0 = max(0, c - search); w1 = c + search
    if w0 < 0 or w1 + len(TMPL) >= len(ea):
        return None
    corr = np.correlate(ea[w0:w1 + len(TMPL)], TMPL, "valid")
    if not len(corr):
        return None
    pk = w0 + int(np.argmax(corr)); s0, s1 = pk - 2, pk + 290
    if s0 < 0 or s1 > len(rx1):
        return None
    a, b, e = rx1[s0:s1], rx2[s0:s1], ea[s0:s1]; m = e > 0.5 * e.max()
    if m.sum() < 8:
        return None
    cr = np.sum(b[m] * np.conj(a[m]))
    return np.degrees(np.angle(cr)), abs(cr) / np.sqrt((np.abs(a[m])**2).sum() * (np.abs(b[m])**2).sum() + 1e-30)


def az_el(lat, lon, alt_ft, LAT, LON, rx_alt=180.0):
    E = (lon - LON) * np.cos(np.radians(LAT)) * 111320.0
    N = (lat - LAT) * 111320.0
    az = np.degrees(np.arctan2(E, N)) % 360
    rng = np.hypot(E, N)
    a = np.asarray(0.0 if alt_ft is None else alt_ft, dtype=float)
    el = np.degrees(np.arctan2(a * 0.3048 - rx_alt, np.maximum(rng, 1.0)))
    return az, el, rng


def geom_phase_deg(az, el, dE, dN, dU=0.0):
    """RX2-RX1 geometric phase (deg) for baseline (dE,dN,dU) m, az/el in deg."""
    azr = np.radians(az); elr = np.radians(el)
    return np.degrees((2 * np.pi / LAM) * (dE * np.sin(azr) * np.cos(elr)
                                           + dN * np.cos(azr) * np.cos(elr)
                                           + dU * np.sin(elr)))


def wrap180(x):
    return (x + 180) % 360 - 180


def circ_mean_deg(x):
    return np.degrees(np.angle(np.mean(np.exp(1j * np.radians(x)))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True)
    ap.add_argument("--rx2", required=True)
    ap.add_argument("--offset-s", type=float, default=60.0)
    ap.add_argument("--dur-s", type=float, default=60.0)
    ap.add_argument("--total-s", type=float, default=0.0, help="total seconds to stream in chunks (0 = just dur-s)")
    ap.add_argument("--chunk-s", type=float, default=60.0, help="chunk size for streaming long captures")
    ap.add_argument("--coh", type=float, default=0.85)
    ap.add_argument("--min-msgs", type=int, default=60)
    ap.add_argument("--lat", type=float, default=41.8825)
    ap.add_argument("--lon", type=float, default=-87.6441)
    ap.add_argument("--dE", type=float, default=1.219, help="assumed baseline East (m); 4 ft")
    ap.add_argument("--dN", type=float, default=-3.048, help="assumed baseline North (m); 10 ft south")
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    ap.add_argument("--figdir", default="figures")
    args = ap.parse_args()

    ac = defaultdict(list)   # icao -> list of (t, az, el, meas_phase, coh)
    npos = 0
    total = args.total_s if args.total_s > 0 else args.dur_s
    nchunks = max(1, int(np.ceil(total / args.chunk_s)))
    print(f"streaming {args.offset_s:.0f}-{args.offset_s+total:.0f} s in {nchunks} x {args.chunk_s:.0f}s chunks ...")
    for ci in range(nchunks):
        cstart = args.offset_s + ci * args.chunk_s
        clen = min(args.chunk_s, args.offset_s + total - cstart)
        if clen <= 1:
            break
        off = int(cstart * FS); n = int(clen * FS)
        msgs = decode(args.rx1, off, n, args.scratch)
        rx1 = load_sc16(args.rx1, n, off); rx2 = load_sc16(args.rx2, n, off); ea = np.abs(rx1)
        for sidx, h in msgs:
            if len(h) != 28 or sidx >= len(rx1):
                continue
            try:
                if pms.df(h) != 17 or pms.crc(h) != 0:
                    continue
                tc = pms.adsb.typecode(h)
                if not (9 <= tc <= 18 or 20 <= tc <= 22):
                    continue
                ic = pms.adsb.icao(h)
            except Exception:
                continue
            r = measure_phase(rx1, rx2, ea, sidx)
            if r is None or r[1] < args.coh:
                continue
            ac[ic].append((cstart + sidx / FS, h, r[0], r[1]))   # (t, hex, phase, coh)
            npos += 1
        del rx1, rx2, ea
        print(f"  chunk {ci+1}/{nchunks} @ {cstart:.0f}s: {npos} position msgs, {len(ac)} aircraft")
    # ---------- even/odd-pair global CPR -> accurate positions, interpolated to each phase time ----------
    # Each aircraft's messages are (t, hex, phase, coh). Decode accurate positions from even/odd message
    # PAIRS within 10 s (global CPR, ~10 m vs the single-message reference decode), then interpolate those
    # fixes onto every phase-measurement time. Removes the single-message position error the ~12*lambda
    # baseline amplifies.
    def safe_alt(h):
        try:
            return pms.adsb.altitude(h) or 0.0
        except Exception:
            return 0.0

    def pair_fixes(rows):
        rows = sorted(rows, key=lambda x: x[0])
        ft, flat, flon = [], [], []
        last = {0: None, 1: None}      # oe_flag -> (t, hex)
        for t, h, _, _ in rows:
            try:
                oe = pms.adsb.oe_flag(h)
            except Exception:
                continue
            other = last[1 - oe]
            last[oe] = (t, h)
            if other is not None and abs(t - other[0]) < 10.0:
                even = (t, h) if oe == 0 else other
                odd = (t, h) if oe == 1 else other
                try:
                    p = pms.adsb.position(even[1], odd[1], even[0], odd[0], args.lat, args.lon)
                except Exception:
                    p = None
                if p is not None:
                    ft.append(t); flat.append(p[0]); flon.append(p[1])
        return np.array(ft), np.array(flat), np.array(flon)

    proc = {}
    nkept = 0
    for ic, rows in ac.items():
        if len(rows) < 4:
            continue
        ft, flat, flon = pair_fixes(rows)
        if len(ft) < 2:
            continue
        rows = sorted(rows, key=lambda x: x[0])
        mt = np.array([r[0] for r in rows]); mph = np.array([r[2] for r in rows]); mco = np.array([r[3] for r in rows])
        malt = np.array([safe_alt(r[1]) for r in rows], float)
        inside = (mt >= ft.min()) & (mt <= ft.max())      # only where interpolation is valid
        if inside.sum() < 3:
            continue
        mt, mph, mco, malt = mt[inside], mph[inside], mco[inside], malt[inside]
        lat_i = np.interp(mt, ft, flat); lon_i = np.interp(mt, ft, flon)
        az, el, rng = az_el(lat_i, lon_i, malt, args.lat, args.lon)
        ok = (rng > 500) & (rng < 400000)
        if ok.sum() < 3:
            continue
        proc[ic] = np.column_stack([mt[ok], az[ok], el[ok], mph[ok], mco[ok], rng[ok]])
        nkept += int(ok.sum())
    ac = proc
    print(f"  after even/odd-pair CPR + interpolation: {nkept} messages across {len(ac)} aircraft")

    allarr = [np.array(v) for v in ac.values()]
    busy = sorted([(ic, np.array(v)) for ic, v in ac.items() if len(v) >= args.min_msgs],
                  key=lambda kv: -len(kv[1]))
    print(f"  {npos} coherent position messages across {len(ac)} aircraft; {len(busy)} with >= {args.min_msgs}")

    # ---------- the self-cal uses ALL coherent position messages (many aircraft, many bearings) ----------
    allrows = np.vstack(allarr) if allarr else np.empty((0, 5))
    idx_all = np.concatenate([np.full(len(v), j) for j, v in enumerate(allarr)]) if allarr else np.array([], int)
    nac = len(allarr)
    az, el, meas = allrows[:, 1], allrows[:, 2], allrows[:, 3]
    g0 = geom_phase_deg(az, el, args.dE, args.dN)
    # pick sign that minimizes wrapped residual spread
    def resid_spread(sign):
        off0 = circ_mean_deg(meas - sign * g0)
        return np.std(wrap180(meas - sign * g0 - off0))
    sign = 1.0 if resid_spread(1.0) <= resid_spread(-1.0) else -1.0

    # ---------- Exp 4 figure: measured vs assumed-geometry prediction ----------
    os.makedirs(args.figdir, exist_ok=True)
    k = min(4, len(busy))
    fig, axs = plt.subplots(2, 2, figsize=(13, 7))
    for i in range(k):
        ic, v = busy[i]; t = v[:, 0]; a = v[:, 1]; e = v[:, 2]; mph = v[:, 3]
        g = sign * geom_phase_deg(a, e, args.dE, args.dN)
        offc = circ_mean_deg(mph - g)
        ax = axs[i // 2, i % 2]
        ax.scatter(t, mph, s=9, label="measured RX2-RX1")
        ax.scatter(t, wrap180(g + offc), s=6, c="orange", label=f"geometry+{offc:+.0f}°")
        ax.set_title(f"{ic.upper()} - {len(v)} msgs"); ax.set_ylim(-185, 185)
        ax.set_xlabel("time (s)"); ax.set_ylabel("phase (deg)")
        if i == 0:
            ax.legend(fontsize=7, loc="lower left")
    fig.suptitle(f"Exp 4: measured vs ASSUMED two-antenna geometry (dE={args.dE:.2f}, dN={args.dN:.2f} m, |d|={np.hypot(args.dE,args.dN):.2f} m)")
    fig.tight_layout(); fig.savefig(f"{args.figdir}/exp4_measured_vs_geometry.png", dpi=110); plt.close(fig)

    # ---------- Exp 5: shared 3-D baseline + PER-AIRCRAFT offset ----------
    # Geometry (dE,dN,dU) is shared across aircraft; each aircraft gets its own phase offset
    # (a nuisance that absorbs the per-emitter cycle ambiguity of the ~12*lambda baseline), exactly
    # as the reference approach fit a per-aircraft offset. The geometry is then constrained by the SHAPE of
    # phase-vs-bearing WITHIN each track, not its constant.
    k = 2 * np.pi / LAM
    onehot = np.zeros((len(az), nac)); onehot[np.arange(len(az)), idx_all] = 1.0

    def per_ac_offset(model):
        o = np.zeros(nac)
        for j in range(nac):
            sel = idx_all == j
            if sel.any():
                o[j] = circ_mean_deg(meas[sel] - model[sel])
        return o

    dE, dN, dU = args.dE * sign, args.dN * sign, 0.0
    offs = per_ac_offset(geom_phase_deg(az, el, dE, dN, dU))
    for _ in range(6):
        gpred = geom_phase_deg(az, el, dE, dN, dU) + offs[idx_all]
        unwrapped = gpred + wrap180(meas - gpred)
        c = np.cos(np.radians(el)); s = np.sin(np.radians(el))
        G = np.column_stack([k * c * np.sin(np.radians(az)), k * c * np.cos(np.radians(az)), k * s])
        A = np.hstack([G, onehot])
        sol, *_ = np.linalg.lstsq(A, np.radians(unwrapped), rcond=None)
        dE, dN, dU = sol[:3]; offs = np.degrees(sol[3:])
    resid = wrap180(meas - (geom_phase_deg(az, el, dE, dN, dU) + offs[idx_all]))
    rms_fit = np.sqrt(np.mean(resid**2))
    off_assumed = per_ac_offset(sign * g0)
    resid_assumed = wrap180(meas - (sign * g0 + off_assumed[idx_all]))
    rms_assumed = np.sqrt(np.mean(resid_assumed**2))
    M2FT = 3.28084
    print("\n=== Exp 5: self-calibrated 3-D baseline + per-aircraft offset ===")
    print(f"  assumed geom : E={args.dE*M2FT:+.1f} N={args.dN*M2FT:+.1f} U=+0.0 ft   residual RMS {rms_assumed:.1f} deg")
    print(f"  FITTED  geom : E={dE*M2FT:+.1f} N={dN*M2FT:+.1f} U={dU*M2FT:+.1f} ft  "
          f"(|d_horiz|={np.hypot(dE,dN):.2f} m, bearing {np.degrees(np.arctan2(dE,dN))%360:.0f} deg)   residual RMS {rms_fit:.1f} deg")
    print(f"  n={len(az)} messages, {nac} aircraft (per-aircraft offset)")
    rng_all = allrows[:, 5]
    print("  residual vs range (decreasing => position-limited; flat => multipath floor):")
    for lo, hi in [(0, 15e3), (15e3, 30e3), (30e3, 60e3), (60e3, 1e12)]:
        sel = (rng_all >= lo) & (rng_all < hi)
        if sel.sum() > 20:
            print(f"    {lo/1e3:3.0f}-{hi/1e3:<3.0f} km: RMS {np.sqrt(np.mean(resid[sel]**2)):4.0f} deg  (n={int(sel.sum())})")

    # Exp 5 figure: 2x2 diagnostics -- residual vs bearing / elevation / time, and measured vs prediction
    tt = allrows[:, 0]
    pred = wrap180(geom_phase_deg(az, el, dE, dN, dU) + offs[idx_all])
    fig, ax = plt.subplots(2, 2, figsize=(13, 8))
    ax[0, 0].scatter(az, resid_assumed, s=4, alpha=.25, label=f"assumed (RMS {rms_assumed:.0f} deg)")
    ax[0, 0].scatter(az, resid, s=4, alpha=.35, c="green", label=f"fitted 3-D (RMS {rms_fit:.0f} deg)")
    ax[0, 0].set_xlabel("azimuth (deg)"); ax[0, 0].set_ylabel("residual (deg)")
    ax[0, 0].set_title("Residual vs bearing"); ax[0, 0].legend(fontsize=8); ax[0, 0].set_ylim(-185, 185)
    ax[0, 1].scatter(pred, meas, s=4, alpha=.25); ax[0, 1].plot([-180, 180], [-180, 180], "k--", lw=.8)
    ax[0, 1].set_xlabel("fitted prediction (deg)"); ax[0, 1].set_ylabel("measured (deg)")
    ax[0, 1].set_title(f"Measured vs prediction (RMS {rms_fit:.0f} deg)")
    ax[1, 0].scatter(el, resid, s=4, alpha=.3, c="green"); ax[1, 0].set_xlabel("elevation (deg)")
    ax[1, 0].set_ylabel("residual (deg)"); ax[1, 0].set_title("Residual vs elevation (vertical baseline?)"); ax[1, 0].set_ylim(-185, 185)
    ax[1, 1].scatter(tt, resid, s=4, alpha=.3, c="green"); ax[1, 1].set_xlabel("time (s)")
    ax[1, 1].set_ylabel("residual (deg)"); ax[1, 1].set_title("Residual vs time (phase drift?)"); ax[1, 1].set_ylim(-185, 185)
    fig.suptitle(f"Exp 5: self-calibrated 3-D baseline  E={dE*M2FT:+.1f} N={dN*M2FT:+.1f} U={dU*M2FT:+.1f} ft, residual RMS {rms_fit:.0f} deg")
    fig.tight_layout(); fig.savefig(f"{args.figdir}/exp5_selfcal_baseline.png", dpi=110); plt.close(fig)
    print(f"figures -> {args.figdir}/exp4_measured_vs_geometry.png, exp5_selfcal_baseline.png")


if __name__ == "__main__":
    main()
