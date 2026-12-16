#!/usr/bin/env python3
"""
adsb_phase.py -- per-aircraft inter-channel (RX2 - RX1) phase vs time from a
coherent two-channel ADS-B capture. Reproduces (and extends) the reference
"Relative RX2-RX1 phase for matched DF17 packets" plots.

Pipeline:
  1. Extract an [offset_s, offset_s+dur_s] chunk of RX1 (SC16Q11, 16-bit) and
     decode it with dump1090-fa (--raw --mlat) -> timestamped hex messages.
  2. For each CRC-valid DF17/18 (112-bit) message: ICAO = hex[2:8],
     sample index = (12 MHz mlat timestamp)/5  (2.4 MSPS -> 12 MHz = x5).
  3. Load RX1 and RX2 for the same window; at each message, align to the
     preamble locally and measure dphi = arg< RX2 . conj(RX1) > over the
     high-SNR message samples, with a coherence gate.
  4. Group by ICAO and plot phase vs time for the busiest aircraft.

FORMAT: these captures are SC16Q11 (signed 16-bit, +/-2047), 2.4 MSPS, 1090 MHz.
Phase is RELATIVE / UNCALIBRATED (includes a constant hardware offset + per-path
propagation); this is the raw "uncorrected" per-packet phase. Read-only.
"""
import argparse
import os
import subprocess
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

FS = 2.4e6
DUMP1090 = "/opt/homebrew/opt/dump1090-fa/bin/dump1090"


def load_sc16(path, n, off):
    v = np.fromfile(path, dtype="<i2", count=n * 2, offset=off * 4)
    return (v[0::2].astype(np.float32) + 1j * v[1::2].astype(np.float32)) / 2048.0


def decode_chunk(rx1_path, off_samp, n_samp, scratch, dump1090=DUMP1090):
    """Extract an SC16Q11 chunk of RX1 and decode with dump1090 --raw --mlat."""
    chunk = os.path.join(scratch, "rx1_chunk.sc16")
    np.fromfile(rx1_path, dtype="<i2", count=n_samp * 2, offset=off_samp * 4).tofile(chunk)
    out = subprocess.run([dump1090, "--ifile", chunk, "--iformat", "SC16Q11", "--raw", "--mlat"],
                         capture_output=True, text=True).stdout
    os.remove(chunk)
    msgs = []
    for ln in out.splitlines():
        ln = ln.strip()
        if not ln.startswith("@") or not ln.endswith(";"):
            continue
        body = ln[1:-1]
        ts, hexmsg = body[:12], body[12:]
        if len(hexmsg) != 28:          # DF17/18 extended squitter = 112 bits = 28 hex
            continue
        df = int(hexmsg[:2], 16) >> 3
        if df not in (17, 18):
            continue
        sidx = int(ts, 16) // 5         # 12 MHz mlat -> 2.4 MSPS sample index
        msgs.append((sidx, hexmsg[2:8].upper(), hexmsg))
    return msgs


_SPU = FS / 1e6  # samples per microsecond (2.4)


def _preamble_template():
    L = int(round(8 * _SPU))
    t = np.zeros(L)
    for x0, x1 in [(0, 0.5), (1.0, 1.5), (3.5, 4.0), (4.5, 5.0)]:
        t[int(round(x0 * _SPU)):int(round(x1 * _SPU))] = 1.0
    t -= t.mean()
    t /= (np.linalg.norm(t) + 1e-9)
    return t


_PREAMBLE = _preamble_template()


def measure_phase(rx1, rx2, ea, sidx, ts_offset=-196, search=60):
    """Locally re-detect this message's preamble near the (offset) dump1090
    timestamp, then measure dphi = arg< RX2 . conj(RX1) > over the whole message's
    high-SNR samples. Returns (dphi_deg, coherence, n_samples)."""
    c = sidx + ts_offset
    w0 = max(0, c - search)
    w1 = c + search
    if w0 < 0 or w1 + len(_PREAMBLE) >= len(ea):
        return None
    corr = np.correlate(ea[w0:w1 + len(_PREAMBLE)], _PREAMBLE, "valid")
    if not len(corr):
        return None
    pk = w0 + int(np.argmax(corr))      # aligned preamble start
    s0, s1 = pk - 2, pk + 290           # preamble + 112 data bits (120 us)
    if s0 < 0 or s1 > len(rx1):
        return None
    a, b, e = rx1[s0:s1], rx2[s0:s1], ea[s0:s1]
    m = e > 0.5 * e.max()               # high-SNR (pulse-on) samples
    if m.sum() < 8:
        return None
    cross = np.sum(b[m] * np.conj(a[m]))    # < RX2 . conj(RX1) >
    coh = np.abs(cross) / np.sqrt(np.sum(np.abs(a[m])**2) * np.sum(np.abs(b[m])**2) + 1e-30)
    return np.degrees(np.angle(cross)), float(coh), int(m.sum())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True)
    ap.add_argument("--rx2", required=True)
    ap.add_argument("--offset-s", type=float, default=60.0)
    ap.add_argument("--dur-s", type=float, default=60.0)
    ap.add_argument("--coh", type=float, default=0.8)
    ap.add_argument("--min-msgs", type=int, default=120, help="min messages for an aircraft to be plotted")
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    ap.add_argument("--figdir", default="figures")
    args = ap.parse_args()

    off = int(args.offset_s * FS)
    n = int(args.dur_s * FS)
    print(f"decoding RX1 chunk: {args.offset_s:.0f}-{args.offset_s + args.dur_s:.0f} s ...")
    msgs = decode_chunk(args.rx1, off, n, args.scratch)
    print(f"  {len(msgs)} CRC-valid DF17/18 messages decoded")

    print("loading both channels for phase measurement ...")
    rx1 = load_sc16(args.rx1, n, off)
    rx2 = load_sc16(args.rx2, n, off)

    rows = []
    ea = np.abs(rx1)
    for sidx, icao, _ in msgs:
        if sidx >= len(rx1):
            continue
        r = measure_phase(rx1, rx2, ea, sidx)
        if r is None:
            continue
        dphi, coh, _ = r
        rows.append((sidx / FS, icao, dphi, coh))
    print(f"  measured phase on {len(rows)} messages")

    from collections import defaultdict
    by = defaultdict(list)
    for t, icao, dphi, coh in rows:
        if coh >= args.coh:
            by[icao].append((t, dphi))
    busy = sorted(by.items(), key=lambda kv: -len(kv[1]))
    busy = [(ic, v) for ic, v in busy if len(v) >= args.min_msgs]
    print(f"  {len(by)} aircraft total; {len(busy)} with >= {args.min_msgs} coherent messages")
    for ic, v in busy[:8]:
        print(f"    {ic}: {len(v)} msgs")

    os.makedirs(args.figdir, exist_ok=True)
    k = min(4, len(busy))
    if k:
        fig, ax = plt.subplots(2, 2, figsize=(12, 7))
        for i in range(k):
            ic, v = busy[i]
            v = np.array(sorted(v))
            axi = ax[i // 2, i % 2]
            axi.scatter(v[:, 0], v[:, 1], s=8)
            axi.set_title(f"{ic} - {len(v)} messages")
            axi.set_ylim(-180, 180)
            axi.set_xlabel("time in recording (s)")
            axi.set_ylabel("RX2 - RX1 phase (deg)")
        fig.suptitle("Relative RX2-RX1 phase for matched DF17 packets (uncorrected)")
        fig.tight_layout()
        fig.savefig(f"{args.figdir}/adsb_peraircraft_phase.png", dpi=110)
        print(f"  figure -> {args.figdir}/adsb_peraircraft_phase.png")


if __name__ == "__main__":
    main()
