#!/usr/bin/env python3
"""hd_decode_attempt.py -- attempt to decode HD Radio (NRSC-5) straight out of the capture.

Extracts one station from the 2-channel capture, frequency-shifts its carrier to DC, resamples to
nrsc5's native 1,488,375 Hz, packs interleaved cu8, and feeds it to the nrsc5 decoder. Because the
capture's true sample rate and spectral sense are not known a priori, it sweeps a small grid of
sample-rate hypotheses x both spectral orientations. With --combine (default) it first COHERENTLY
combines the two antennas (ch0 + phase-aligned ch1) for ~+3 dB -- the one SNR boost the dual-channel
setup allows.

RESULT ON capture02 (see research/HD_GROUND_TRUTH.md): across the strongest stations, both
orientations, the fs grid, AND coherent combining, nrsc5 never synchronises. The HD digital
sidebands sit below nrsc5's acquisition threshold on this wideband survey capture (~20-40 dB under
the analog). This is a controlled negative (the same nrsc5 binary decodes its own bundled sample,
and this exact resampler round-trips that sample and still decodes): SNR-limited, not a tooling
issue. Pulling coordinates needs a dedicated, higher-gain, single-station capture.

Requires: scipy, and the nrsc5 decoder built separately (github.com/argilo/nrsc5); pass its binary
with --nrsc5 (nrsc5 reads cu8 at 1,488,375 Hz; for file input the invocation is `nrsc5 -r FILE 0`,
program number only, no frequency). Read-only on the capture.

Run from the project dir, e.g.:
  python scripts/hd_decode_attempt.py --carrier 91.408 --nrsc5 /path/to/nrsc5
"""
import argparse, subprocess, math, os, tempfile
from fractions import Fraction
import numpy as np
from scipy.signal import resample_poly

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--iq", default="data/capture02.sink")
ap.add_argument("--nrsc5", default="nrsc5", help="path to the built nrsc5 binary")
ap.add_argument("--carrier", type=float, required=True, help="measured carrier freq in MHz (capture axis)")
ap.add_argument("--seconds", type=float, default=10.0)
ap.add_argument("--fs", type=float, default=12.5e6, help="nominal assumed sample rate (Hz)")
ap.add_argument("--center", type=float, default=95.5e6)
ap.add_argument("--start", type=int, default=60_000_000, help="start sample offset into the capture")
ap.add_argument("--combine", dest="combine", action="store_true", default=True,
                help="coherently combine both antennas (default)")
ap.add_argument("--no-combine", dest="combine", action="store_false", help="use ch0 only")
args = ap.parse_args()

FS = args.fs; CENTER = args.center; START = args.start
NRSC5_RATE = 1_488_375
FS_HYP = [12.49e6, 12.50e6, 12.51e6, 12.52e6, 12.53e6, 12.54e6, 12.55e6, 12.56e6, 12.57e6]

f_off = args.carrier * 1e6 - CENTER
nsamp = int(args.seconds * FS)

# refine carrier to the local PSD peak (+-60 kHz), from ch0
with open(args.iq, "rb") as fh:
    fh.seek(START * 16); probe = np.fromfile(fh, dtype=np.complex64, count=(1 << 21) * 2)
m = probe.size // 2; cp = np.ascontiguousarray(probe[:m * 2].reshape(m, 2)[:, 0])
NF = 1 << 16; w = np.hanning(NF); M = cp.size // NF
X = np.fft.fftshift((np.abs(np.fft.fft(cp[:M * NF].reshape(M, NF) * w, axis=1)) ** 2).mean(0))
fr = (np.arange(NF) - NF // 2) * (FS / NF); sel = np.abs(fr - f_off) < 60e3
f_off = float(fr[sel][np.argmax(X[sel])])
print("carrier %.4f MHz (off %.1f kHz)" % ((CENTER + f_off) / 1e6, f_off / 1e3))

# read channel(s), mix carrier to DC (continuous phase across chunks)
ch0 = np.empty(nsamp, dtype=np.complex64)
ch1 = np.empty(nsamp, dtype=np.complex64) if args.combine else None
CH = 1 << 22; done = 0
with open(args.iq, "rb") as fh:
    fh.seek(START * 16)
    while done < nsamp:
        raw = np.fromfile(fh, dtype=np.complex64, count=min(CH, nsamp - done) * 2); mm = raw.size // 2
        if mm == 0:
            break
        fr2 = raw[:mm * 2].reshape(mm, 2); n0 = done + np.arange(mm)
        ph = np.exp(-2j * np.pi * f_off * n0 / FS).astype(np.complex64)
        ch0[done:done + mm] = fr2[:, 0] * ph
        if args.combine:
            ch1[done:done + mm] = fr2[:, 1] * ph
        done += mm
ch0 = ch0[:done]

# isolate the TARGET station first (decimate /8 -> keeps +-781 kHz around DC), THEN combine
inter0 = resample_poly(ch0, 1, 8).astype(np.complex64); del ch0
if args.combine:
    ch1 = ch1[:done]
    inter1 = resample_poly(ch1, 1, 8).astype(np.complex64); del ch1
    cc = np.vdot(inter0, inter1)  # <conj(ch0) ch1> on the target band
    dphi = math.atan2(cc.imag, cc.real)
    coh = abs(cc) / math.sqrt(np.vdot(inter0, inter0).real * np.vdot(inter1, inter1).real)
    inter = (inter0 + inter1 * np.exp(-1j * dphi)).astype(np.complex64)
    print("read %.1f Ms/ch | COMBINED, target-band coherence=%.3f dphi=%.1f deg (+%.1f dB ideal)\n"
          % (done / 1e6, coh, math.degrees(dphi), 10 * math.log10(2)))
else:
    inter = inter0
    print("read %.1f Ms | ch0 only\n" % (done / 1e6))

tmp = tempfile.NamedTemporaryFile(suffix=".cu8", delete=False).name


def pack_cu8(y):
    flat = np.concatenate([y.real, y.imag]).astype(np.float32)
    s = 115.0 / (np.percentile(np.abs(flat), 99.9) + 1e-12)
    iq = np.empty(y.size * 2, dtype=np.float32); iq[0::2] = y.real * s; iq[1::2] = y.imag * s
    np.clip(np.round(iq + 127.5), 0, 255).astype(np.uint8).tofile(tmp)


def run_nrsc5():
    try:
        r = subprocess.run([args.nrsc5, "-l", "1", "-o", os.devnull, "-t", "raw", "-r", tmp, "0"],
                           capture_output=True, text=True, timeout=90)
    except FileNotFoundError:
        raise SystemExit("nrsc5 binary not found at %r -- build it (github.com/argilo/nrsc5) and pass --nrsc5" % args.nrsc5)
    except subprocess.TimeoutExpired:
        return 0, ""
    o = r.stdout + r.stderr
    hits = sum(k in o for k in ("Synchronized", "MER:", "Station name", "Station location", "Audio program"))
    return hits, o


best = (0, None, None, "")
print("fs_hyp(MHz)  orient   lock-signals")
for fsh in FS_HYP:
    frac = Fraction(round(11907000), round(fsh)).limit_denominator(60000)  # 11907000/fs = 1,488,375 / (fs/8)
    y = resample_poly(inter, frac.numerator, frac.denominator).astype(np.complex64)
    for name, yy in (("normal", y), ("conj", y.conj())):
        pack_cu8(yy); hits, out = run_nrsc5()
        print("  %6.3f     %-6s   %s%s" % (fsh / 1e6, name, hits, "  <-- LOCK" if hits > 0 else ""))
        if hits > best[0]:
            best = (hits, fsh, name, out)

print()
if best[0] > 0:
    print("=== LOCK: fs=%.3f MHz %s ===" % (best[1] / 1e6, best[2]))
    for ln in best[3].splitlines():
        if any(k in ln for k in ("Synchro", "MER", "Audio", "Station", "Title", "Slogan", "location", "Country", "facility")):
            print("  " + ln)
else:
    print("=== NO LOCK on any fs / orientation -- HD not recoverable from this extraction (SNR-limited) ===")
os.path.exists(tmp) and os.remove(tmp)
