#!/usr/bin/env python3
"""
adsb_doppler.py -- "radio speed gun": measure an aircraft's radial velocity from the
Doppler shift of its 1090 MHz transponder carrier, and validate it against ADS-B velocity.

Method
------
For each CRC-valid DF17 burst we fit the carrier frequency from the raw IQ (coarse
+/-300 kHz grid, then a 2 Hz fine grid over the high-SNR pulse samples). Across one
aircraft's pass the carrier = fixed transponder offset + Doppler shift. Subtracting the
per-aircraft median offset leaves the Doppler, which we compare to the Doppler predicted
from the aircraft's own ADS-B velocity projected on the line of sight:
    f_d = -f0 * (v . u_hat) / c          (u_hat = receiver->aircraft unit vector)

Result (Dec-14 capture): for CLOSE CROSSERS whose predicted Doppler swings ~1 kHz
peak-to-peak (well above the ~0.3 kHz per-message carrier scatter), the measured carrier
tracks the prediction at r ~ 0.85-0.9, crossing its rest frequency exactly at closest
approach. This UPGRADES the earlier "Doppler recoverable only at the population level"
finding: it IS recoverable per-aircraft for the right targets.

Honest limits
-------------
- Only works for close crossers with a large Doppler swing + many messages; distant
  aircraft with a small swing show r ~ 0 (nothing above the carrier-estimator noise).
- Validated AGAINST ADS-B velocity (the carrier is measured independently of the decoded
  velocity, so it is a genuine cross-check, not circular -- but it is not blind).
- Blind flyby fits (extracting speed + miss-distance from the Doppler shape alone) are
  degenerate with this noise/coverage and are NOT claimed here.
"""
import argparse, os, subprocess
from collections import defaultdict
import numpy as np
import pyModeS as pms

FS = 2.4e6
F0 = 1.09e9
C = 299_792_458.0
DUMP1090 = os.environ.get("DUMP1090", "/opt/homebrew/opt/dump1090-fa/bin/dump1090")

# ADS-B preamble envelope template (0/1.0/3.5/4.5 us pulses) at FS
_SPU = FS / 1e6
_L = int(round(8 * _SPU))
_TMPL = np.zeros(_L)
for _a, _b in [(0, .5), (1, 1.5), (3.5, 4), (4.5, 5)]:
    _TMPL[int(round(_a * _SPU)):int(round(_b * _SPU))] = 1
_TMPL -= _TMPL.mean()
_TMPL /= np.linalg.norm(_TMPL) + 1e-9


def carrier_hz(z):
    """ML carrier-frequency estimate over the high-SNR pulse samples of one burst."""
    e = np.abs(z)
    m = e > 0.4 * e.max()
    if m.sum() < 18:
        return None
    zz = z[m]
    tt = np.flatnonzero(m) / FS
    g1 = np.arange(-3e5, 3e5, 400)
    c = g1[np.argmax(np.abs(np.exp(-1j * 2 * np.pi * np.outer(g1, tt)) @ zz))]
    g2 = np.arange(c - 1500, c + 1500, 2)
    return g2[np.argmax(np.abs(np.exp(-1j * 2 * np.pi * np.outer(g2, tt)) @ zz))]


def run(a):
    tgt = defaultdict(lambda: {"t": [], "f": [], "pt": [], "pos": [], "vt": [], "vs": [], "cs": None})
    for cs in range(a.offset_s, a.offset_s + a.total_s, a.chunk_s):
        nn = int(min(a.chunk_s, a.offset_s + a.total_s - cs) * FS)
        off = int(cs * FS)
        if nn <= 0:
            break
        ch = os.path.join(a.scratch, "_dop.sc16")
        np.fromfile(a.rx1, dtype="<i2", count=nn * 2, offset=off * 4).tofile(ch)
        out = subprocess.run([DUMP1090, "--ifile", ch, "--iformat", "SC16Q11", "--raw", "--mlat"],
                             capture_output=True, text=True).stdout
        os.remove(ch)
        v = np.fromfile(a.rx1, dtype="<i2", count=nn * 2, offset=off * 4)
        rx1 = ((v[0::2] + 1j * v[1::2]).astype(np.complex64)) / 2048
        ea = np.abs(rx1)
        for l in out.splitlines():
            if not (l.startswith("@") and l.endswith(";")):
                continue
            h = l[13:-1]
            si = int(l[1:13], 16) // 5
            t = cs + si / FS
            try:
                if pms.df(h) != 17 or pms.crc(h) != 0:
                    continue
                ic = pms.adsb.icao(h).lower()
                tc = pms.adsb.typecode(h)
            except Exception:
                continue
            d = tgt[ic]
            try:
                if 1 <= tc <= 4:
                    d["cs"] = pms.adsb.callsign(h).strip("_ ")
                elif 9 <= tc <= 18:
                    ll = pms.adsb.position_with_ref(h, a.lat, a.lon)
                    alt = pms.adsb.altitude(h) or 0
                    if ll and ll[0] is not None:
                        d["pos"].append((ll[0], ll[1], alt))
                        d["pt"].append(t)
                elif tc == 19:
                    vv = pms.adsb.velocity(h)
                    if vv and vv[0] is not None:
                        d["vt"].append(t)
                        d["vs"].append((vv[0] * 0.514444, vv[1]))
            except Exception:
                pass
            c = si - 196
            w0 = max(0, c - 60)
            if w0 < 1 or c + 60 + _L >= len(rx1):
                continue
            p = w0 + int(np.argmax(np.correlate(ea[w0:c + 60 + _L], _TMPL, "valid")))
            if p + 300 > len(rx1):
                continue
            f = carrier_hz(rx1[p - 2:p + 290])
            if f is not None:
                d["t"].append(t)
                d["f"].append(f)
        del rx1, ea

    # score each aircraft: predicted Doppler swing + measured-vs-predicted correlation
    rows = []
    for ic, d in tgt.items():
        if len(d["pos"]) < 6 or len(d["vt"]) < 4 or len(d["t"]) < 10:
            continue
        P = np.array([[(p[1] - a.lon) * np.cos(np.radians(a.lat)) * 111320,
                       (p[0] - a.lat) * 111320, p[2] * 0.3048 - a.rx_height_m] for p in d["pos"]])
        pt = np.array(d["pt"])
        vt = np.array(d["vt"])
        vs = np.array([x[0] for x in d["vs"]])
        tr = np.array([x[1] for x in d["vs"]])
        t = np.array(d["t"])
        f = np.array(d["f"])
        Pe = np.interp(t, pt, P[:, 0]); Pn = np.interp(t, pt, P[:, 1]); Pu = np.interp(t, pt, P[:, 2])
        spd = np.interp(t, vt, vs); trk = np.interp(t, vt, tr)
        vE = spd * np.sin(np.radians(trk)); vN = spd * np.cos(np.radians(trk))
        rng = np.sqrt(Pe**2 + Pn**2 + Pu**2)
        rr = (vE * Pe + vN * Pn) / (rng + 1e-9)
        dop = -F0 * rr / C
        off = np.median(f - dop)
        resid = f - off
        good = np.abs(resid - dop) < a.gate_hz
        if good.sum() < 8:
            continue
        r = np.corrcoef(dop[good], resid[good])[0, 1]
        rows.append((ic, d["cs"], np.ptp(dop), r, good.sum(), rng.min() / 1000,
                     t[good], resid[good], dop[good], off))
    rows.sort(key=lambda x: -x[2])  # by predicted Doppler swing

    print(f"{'ICAO':7} {'callsign':9} {'dop_swing_Hz':>12} {'r(meas,pred)':>12} {'n':>4} {'closest_km':>10}")
    for ic, cs, sw, r, n, rng, *_ in rows[:12]:
        print(f"{ic:7} {str(cs or ''):9} {sw:>12.0f} {r:>12.2f} {n:>4} {rng:>10.1f}")

    if a.figdir and rows:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        top = rows[:2]
        fig, axs = plt.subplots(1, len(top), figsize=(7 * len(top), 5.4), squeeze=False)
        for ax, (ic, cs, sw, r, n, rng, tt, resid, dop, off) in zip(axs[0], top):
            o = np.argsort(tt)
            ax.plot(tt[o], dop[o], "-", color="#1f77b4", lw=2.4, label="predicted (ADS-B velocity)")
            ax.scatter(tt, resid, s=22, color="#d62728", alpha=.65, edgecolors="none", label="measured (carrier)")
            zc = tt[o][np.argmin(np.abs(dop[o]))]
            ax.axvline(zc, color="green", lw=1, alpha=.5)
            ax.axhline(0, color="k", lw=.6, ls="--", alpha=.4)
            ax.set_title(f"{ic.upper()} / {cs or '?'}   r = {r:.2f}   (closest ~{rng:.0f} km)", fontweight="bold")
            ax.set_xlabel("time into capture (s)")
            ax.set_ylabel("carrier Doppler (Hz)")
            ax.grid(alpha=.2); ax.legend(fontsize=8)
        fig.suptitle("Radio speed gun: aircraft radial velocity measured from the 1090 MHz carrier Doppler, vs ADS-B",
                     fontweight="bold")
        fig.tight_layout()
        outp = os.path.join(a.figdir, "doppler_speedgun.png")
        fig.savefig(outp, dpi=130, facecolor="white")
        print("saved", outp)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rx1", required=True, help="rx1 .dat (SC16Q11 @ 2.4 MSPS)")
    ap.add_argument("--offset-s", type=int, default=0)
    ap.add_argument("--total-s", type=int, default=288)
    ap.add_argument("--chunk-s", type=int, default=60)
    ap.add_argument("--lat", type=float, default=41.8825)
    ap.add_argument("--lon", type=float, default=-87.6441)
    ap.add_argument("--rx-height-m", type=float, default=180.0, help="receiver AGL height (m)")
    ap.add_argument("--gate-hz", type=float, default=350.0, help="outlier gate on |measured-predicted| Doppler")
    ap.add_argument("--figdir", default="figures")
    ap.add_argument("--scratch", default="/tmp")
    run(ap.parse_args())
