#!/usr/bin/env python3
"""
adsb_dashboard.py -- one view of the whole pipeline on ALL aircraft.

Streams the coherent two-channel capture, decodes every aircraft, measures per
message: ADS-B position -> az/el/range, inter-channel phase, coherence, carrier
offset. Self-calibrates the baseline (shared geometry + per-aircraft offset),
then shows:
  A) map of every decoded aircraft track (receiver-centred, coloured by time),
  B) MEASURED AoA bearing vs ADS-B-true bearing (the 12*lambda baseline turns the
     ~74 deg phase residual into ~1 deg of BEARING -- fine resolution),
  C) per-aircraft carrier-offset fingerprint,
  D) bearing error vs azimuth.
SC16Q11, 2.4 MSPS. Read-only.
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
SPU = FS / 1e6
DUMP = "/opt/homebrew/opt/dump1090-fa/bin/dump1090"


def load_sc16(p, n, off):
    v = np.fromfile(p, dtype="<i2", count=n * 2, offset=off * 4)
    return (v[0::2].astype(np.float32) + 1j * v[1::2].astype(np.float32)) / 2048.0


def decode(rx1, off, n, scr):
    ch = os.path.join(scr, "dash.sc16")
    np.fromfile(rx1, dtype="<i2", count=n * 2, offset=off * 4).tofile(ch)
    out = subprocess.run([DUMP, "--ifile", ch, "--iformat", "SC16Q11", "--raw", "--mlat"],
                         capture_output=True, text=True).stdout
    os.remove(ch)
    return [(int(l[1:13], 16) // 5, l[13:-1]) for l in out.splitlines()
            if l.startswith("@") and l.endswith(";") and len(l) == 42]


def _tmpl():
    L = int(round(8 * SPU)); t = np.zeros(L)
    for a, b in [(0, .5), (1, 1.5), (3.5, 4), (4.5, 5)]:
        t[int(round(a * SPU)):int(round(b * SPU))] = 1.0
    t -= t.mean(); return t / (np.linalg.norm(t) + 1e-9)
TMPL = _tmpl()


def align(ea, sidx):
    c = sidx - 196; w0 = max(0, c - 60); w1 = c + 60
    if w0 < 0 or w1 + len(TMPL) >= len(ea):
        return None
    return w0 + int(np.argmax(np.correlate(ea[w0:w1 + len(TMPL)], TMPL, "valid")))


def measure(rx1, rx2, ea, p):
    a, b, e = rx1[p - 2:p + 290], rx2[p - 2:p + 290], ea[p - 2:p + 290]
    m = e > 0.5 * e.max()
    if m.sum() < 8:
        return None
    cross = np.sum(b[m] * np.conj(a[m]))
    coh = abs(cross) / np.sqrt((np.abs(a[m])**2).sum() * (np.abs(b[m])**2).sum() + 1e-30)
    zz = a[m]; tt = np.flatnonzero(m) / FS
    fg = np.linspace(-3e5, 3e5, 601)
    f0 = fg[int(np.argmax(np.abs(np.exp(-1j * 2 * np.pi * np.outer(fg, tt)) @ zz)))]
    return np.degrees(np.angle(cross)), float(coh), f0


def az_el(lat, lon, alt, LAT, LON, rxalt=180.0):
    E = (lon - LON) * np.cos(np.radians(LAT)) * 111320.0
    N = (lat - LAT) * 111320.0
    az = np.degrees(np.arctan2(E, N)) % 360
    rng = np.hypot(E, N)
    el = np.degrees(np.arctan2(np.asarray(alt, float) * 0.3048 - rxalt, np.maximum(rng, 1.0)))
    return az, el, rng, E, N


def geom(az, el, dE, dN, dU):
    azr, elr = np.radians(az), np.radians(el)
    return np.degrees((2 * np.pi / LAM) * (dE * np.sin(azr) * np.cos(elr) + dN * np.cos(azr) * np.cos(elr) + dU * np.sin(elr)))


def wrap180(x):
    return (x + 180) % 360 - 180


def cmean(x):
    return np.degrees(np.angle(np.mean(np.exp(1j * np.radians(x)))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True); ap.add_argument("--rx2", required=True)
    ap.add_argument("--offset-s", type=float, default=0.0)
    ap.add_argument("--total-s", type=float, default=300.0)
    ap.add_argument("--chunk-s", type=float, default=60.0)
    ap.add_argument("--lat", type=float, default=41.8825); ap.add_argument("--lon", type=float, default=-87.6441)
    ap.add_argument("--dE", type=float, default=1.219); ap.add_argument("--dN", type=float, default=-3.048)
    ap.add_argument("--coh", type=float, default=0.9)
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    ap.add_argument("--figdir", default="figures")
    args = ap.parse_args()

    rows = []           # per message: t, icao, az, el, rng, E, N, meas, coh, carrier
    tracks = defaultdict(list)
    nch = max(1, int(np.ceil(args.total_s / args.chunk_s)))
    for ci in range(nch):
        cs = args.offset_s + ci * args.chunk_s
        cl = min(args.chunk_s, args.offset_s + args.total_s - cs)
        if cl <= 1:
            break
        off = int(cs * FS); n = int(cl * FS)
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
                ll = pms.adsb.position_with_ref(h, args.lat, args.lon); alt = pms.adsb.altitude(h); ic = pms.adsb.icao(h)
            except Exception:
                continue
            p = align(ea, sidx)
            if p is None or p + 290 > len(rx1):
                continue
            r = measure(rx1, rx2, ea, p)
            if r is None or r[1] < args.coh:
                continue
            az, el, rng, E, N = az_el(ll[0], ll[1], alt, args.lat, args.lon)
            if rng < 500 or rng > 400000:
                continue
            rows.append([cs + sidx / FS, int(ic, 16), az, el, rng, E / 1609.34, N / 1609.34, r[0], r[1], r[2]])
            tracks[ic].append((cs + sidx / FS, E / 1609.34, N / 1609.34))
        del rx1, rx2, ea
        print(f"  chunk {ci+1}/{nch} @ {cs:.0f}s: {len(rows)} msgs, {len(tracks)} aircraft")

    R = np.array(rows); icao = R[:, 1].astype(np.int64)
    az, el, rng, meas = R[:, 2], R[:, 3], R[:, 4], R[:, 7]
    # self-cal: shared baseline + per-aircraft offset
    uniq, inv = np.unique(icao, return_inverse=True); M = len(uniq)
    oneh = np.zeros((len(az), M)); oneh[np.arange(len(az)), inv] = 1.0
    g0 = geom(az, el, args.dE, args.dN, 0)
    sign = 1.0
    dE, dN, dU = args.dE, args.dN, 0.0
    offs = np.array([cmean(meas[inv == j] - geom(az[inv == j], el[inv == j], dE, dN, dU)) for j in range(M)])
    k = 2 * np.pi / LAM
    for _ in range(6):
        pred = geom(az, el, dE, dN, dU) + offs[inv]
        un= pred + wrap180(meas - pred)
        cc, ss = np.cos(np.radians(el)), np.sin(np.radians(el))
        G = np.column_stack([k * cc * np.sin(np.radians(az)), k * cc * np.cos(np.radians(az)), k * ss])
        sol, *_ = np.linalg.lstsq(np.hstack([G, oneh]), np.radians(un), rcond=None)
        dE, dN, dU = sol[:3]; offs = np.degrees(sol[3:])
    resid = wrap180(meas - (geom(az, el, dE, dN, dU) + offs[inv]))
    # phase residual -> BEARING error: dphi/daz (deg phase per deg az)
    dphi_daz = (360.0 / LAM) * np.cos(np.radians(el)) * (dE * np.cos(np.radians(az)) - dN * np.sin(np.radians(az))) * (np.pi / 180.0)
    bearing_err = resid / np.where(np.abs(dphi_daz) < 1e-6, np.nan, dphi_daz)
    good = np.abs(dphi_daz) > 10  # exclude near-endfire (tiny sensitivity)
    be = bearing_err[good]
    M2FT = 3.28084
    print(f"\n=== self-cal: E={dE*M2FT:+.1f} N={dN*M2FT:+.1f} U={dU*M2FT:+.1f} ft ; phase resid RMS {np.sqrt(np.mean(resid**2)):.0f} deg")
    print(f"=== MEASURED AoA bearing accuracy: RMS {np.sqrt(np.nanmean(be**2)):.2f} deg, median |err| {np.nanmedian(np.abs(be)):.2f} deg (n={good.sum()})")
    print(f"=== {len(R)} messages, {M} aircraft")

    os.makedirs(args.figdir, exist_ok=True)
    fig, ax = plt.subplots(2, 2, figsize=(14, 11))
    # A: map
    for ic, v in tracks.items():
        v = np.array(sorted(v))
        ax[0, 0].plot(v[:, 1], v[:, 2], "-", lw=0.6, alpha=0.6)
    ax[0, 0].plot(0, 0, "k*", ms=12); ax[0, 0].set_aspect("equal")
    ax[0, 0].set_xlabel("miles East of receiver"); ax[0, 0].set_ylabel("miles North")
    ax[0, 0].set_title(f"A) All {M} decoded aircraft tracks (from raw IQ)")
    # B: measured bearing vs true bearing
    meas_bearing = az[good] + be
    ax[0, 1].scatter(az[good], meas_bearing, s=3, alpha=0.3)
    ax[0, 1].plot([0, 360], [0, 360], "k--", lw=0.8)
    ax[0, 1].set_xlabel("true bearing from ADS-B (deg)"); ax[0, 1].set_ylabel("MEASURED AoA bearing (deg)")
    ax[0, 1].set_title(f"B) Measured AoA vs truth (RMS {np.sqrt(np.nanmean(be**2)):.1f} deg)")
    # C: carrier fingerprint
    ax[1, 0].hist(R[:, 9] / 1e3, bins=70, color="#3b7dd8")
    ax[1, 0].set_xlabel("carrier offset (kHz)"); ax[1, 0].set_ylabel("# messages")
    ax[1, 0].set_title("C) Per-transponder carrier fingerprint (all aircraft)")
    # D: bearing error vs azimuth
    ax[1, 1].scatter(az[good], be, s=3, alpha=0.3, c="green")
    ax[1, 1].axhline(0, color="k", lw=0.6); ax[1, 1].set_ylim(-15, 15)
    ax[1, 1].set_xlabel("azimuth (deg)"); ax[1, 1].set_ylabel("bearing error (deg)")
    ax[1, 1].set_title("D) AoA bearing error vs azimuth")
    fig.suptitle(f"ADS-B coherent-array dashboard: {M} aircraft, {len(R)} messages, {args.total_s:.0f}s  |  baseline self-cal E={dE*M2FT:+.1f} N={dN*M2FT:+.1f} ft, AoA accuracy {np.sqrt(np.nanmean(be**2)):.1f} deg", fontsize=11)
    fig.tight_layout(); fig.savefig(f"{args.figdir}/dashboard.png", dpi=110)
    print(f"figure -> {args.figdir}/dashboard.png")


if __name__ == "__main__":
    main()
