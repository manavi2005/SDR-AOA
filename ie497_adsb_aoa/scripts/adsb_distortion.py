#!/usr/bin/env python3
"""
adsb_distortion.py -- per-aircraft RF signature (Exp 6).

What IS extractable at 2.4 MSPS (the ADS-B *pulse shape* is undersampled -- 0.5 us
pulse ~ 2 MHz BW vs +/-1.2 MHz captured -- so rise-time/pulse-shape distortion is
NOT recoverable; that needs >=4-5 MSPS):
  - CARRIER FREQUENCY OFFSET per message: the transponder carrier sits at 1090 MHz
    + a small error; over the 120 us burst that is a slow phase ramp, well sampled.
    = a real per-airframe RF fingerprint (+ receiver LO offset common to all + Doppler).
  - CARRIER COHERENCE: |matched sum| / sum|amp| at the best offset; 1 = clean single
    carrier, lower = multipath / distortion / collision. A distortion/quality indicator.
  - Amplitude / received power.

This file measures those per message and groups by ICAO. Capture: SC16Q11, 2.4 MSPS.
Read-only. (ideal_envelope() kept for reference / future higher-rate captures.)
"""
import argparse
import os
import subprocess
from collections import defaultdict
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

FS = 2.4e6
SPU = FS / 1e6
DUMP = "/opt/homebrew/opt/dump1090-fa/bin/dump1090"


def load_sc16(path, n, off):
    v = np.fromfile(path, dtype="<i2", count=n * 2, offset=off * 4)
    return (v[0::2].astype(np.float32) + 1j * v[1::2].astype(np.float32)) / 2048.0


def decode(rx1, off, n, scratch):
    chunk = os.path.join(scratch, "d.sc16")
    np.fromfile(rx1, dtype="<i2", count=n * 2, offset=off * 4).tofile(chunk)
    out = subprocess.run([DUMP, "--ifile", chunk, "--iformat", "SC16Q11", "--raw", "--mlat"],
                         capture_output=True, text=True).stdout
    os.remove(chunk)
    return [(int(ln[1:13], 16) // 5, ln[13:-1]) for ln in out.splitlines()
            if ln.startswith("@") and ln.endswith(";") and len(ln) == 42]


def ideal_envelope(hexmsg, spu=SPU):
    nbits = 4 * len(hexmsg)
    bits = bin(int(hexmsg, 16))[2:].zfill(nbits)
    pulses = [(0.0, 0.5), (1.0, 1.5), (3.5, 4.0), (4.5, 5.0)]
    for i, b in enumerate(bits):
        base = 8.0 + i
        pulses.append((base, base + 0.5) if b == "1" else (base + 0.5, base + 1.0))
    L = int(round((8 + nbits) * spu))
    env = np.zeros(L)
    for k in range(L):
        s0, s1 = (k - 0.5) / spu, (k + 0.5) / spu
        env[k] = min(1.0, sum(max(0.0, min(s1, b) - max(s0, a)) for a, b in pulses) * spu)
    return env


def _tmpl():
    L = int(round(8 * SPU)); t = np.zeros(L)
    for a, b in [(0, .5), (1, 1.5), (3.5, 4), (4.5, 5)]:
        t[int(round(a * SPU)):int(round(b * SPU))] = 1.0
    t -= t.mean(); return t / (np.linalg.norm(t) + 1e-9)
TMPL = _tmpl()


def align(ea, sidx, ts_off=-196, search=60):
    c = sidx + ts_off; w0 = max(0, c - search); w1 = c + search
    if w0 < 0 or w1 + len(TMPL) >= len(ea):
        return None
    return w0 + int(np.argmax(np.correlate(ea[w0:w1 + len(TMPL)], TMPL, "valid")))


def carrier_fit(z, fs=FS, fmax=400e3):
    """ML carrier offset over a message's pulse samples (high-|z|): the f that
    maximises |sum z exp(-j2pi f t)|. Returns (f0_Hz, coherence, mean_amp)."""
    e = np.abs(z)
    m = e > 0.5 * e.max()
    if m.sum() < 16:
        return None
    zz = z[m]; t = np.flatnonzero(m) / fs
    fg = np.linspace(-fmax, fmax, 801)
    S = np.abs(np.exp(-1j * 2 * np.pi * np.outer(fg, t)) @ zz)
    f0 = fg[int(np.argmax(S))]
    fg2 = np.linspace(f0 - 600, f0 + 600, 241)                 # refine
    S2 = np.abs(np.exp(-1j * 2 * np.pi * np.outer(fg2, t)) @ zz)
    f0 = fg2[int(np.argmax(S2))]
    coh = S2.max() / np.sum(np.abs(zz))
    return f0, float(coh), float(e[m].mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True)
    ap.add_argument("--offset-s", type=float, default=60.0)
    ap.add_argument("--dur-s", type=float, default=60.0)
    ap.add_argument("--min-msgs", type=int, default=40)
    ap.add_argument("--figdir", default="figures")
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    args = ap.parse_args()

    off = int(args.offset_s * FS); n = int(args.dur_s * FS)
    msgs = [(s, h) for s, h in decode(args.rx1, off, n, args.scratch) if len(h) == 28]
    rx1 = load_sc16(args.rx1, n, off); ea = np.abs(rx1); noise = np.median(ea)
    print(f"{len(msgs)} DF17/18 messages")

    ac = defaultdict(list)     # icao -> [(t, f0, coh, amp)]
    nclean = 0
    for s, h in msgs:
        p = align(ea, s)
        if p is None or p + 288 > len(rx1):
            continue
        pre = ea[p:p + 19].max(); datpk = ea[p + 20:p + 288].max()
        if not (pre > 0 and 0.6 < datpk / pre < 1.6 and datpk > 4 * noise):   # clean / non-collided
            continue
        r = carrier_fit(rx1[p:p + 288])
        if r is None or r[1] < 0.7:
            continue
        ac[h[2:8].upper()].append((p / FS, r[0], r[1], r[2]))
        nclean += 1
    print(f"  {nclean} clean messages with a good carrier fit across {len(ac)} aircraft")

    busy = sorted([(ic, np.array(v)) for ic, v in ac.items() if len(v) >= args.min_msgs],
                  key=lambda kv: -len(kv[1]))
    allf = np.concatenate([np.array(v)[:, 1] for v in ac.values()]) if ac else np.array([])
    print(f"  {len(busy)} aircraft with >= {args.min_msgs} msgs")
    for ic, v in busy[:8]:
        print(f"    {ic}: {len(v):3d} msgs  carrier {np.median(v[:,1])/1e3:+7.1f} kHz  (within-aircraft std {v[:,1].std()/1e3:.2f} kHz)  coh {np.median(v[:,2]):.2f}")

    os.makedirs(args.figdir, exist_ok=True)
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.5))
    for ic, v in busy[:18]:
        ax[0].scatter(v[:, 0], v[:, 1] / 1e3, s=7)
    ax[0].set_xlabel("time in recording (s)"); ax[0].set_ylabel("carrier offset (kHz)")
    ax[0].set_title(f"Per-aircraft carrier offset vs time ({len(busy)} aircraft shown)\n(flat per plane = stable transponder; different planes differ)")
    if len(allf):
        ax[1].hist(allf / 1e3, bins=60, color="#3b7dd8")
    ax[1].set_xlabel("carrier offset (kHz)"); ax[1].set_ylabel("# messages")
    ax[1].set_title("Distribution of per-message carrier offsets\n(spread across aircraft = the RF fingerprint)")
    fig.tight_layout(); fig.savefig(f"{args.figdir}/exp6_carrier_offset.png", dpi=110)
    print(f"figure -> {args.figdir}/exp6_carrier_offset.png")


if __name__ == "__main__":
    main()
