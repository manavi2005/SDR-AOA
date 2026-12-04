#!/usr/bin/env python3
"""hd_sideband_check.py -- does the capture carry HD Radio (IBOC / NRSC-5) digital sidebands?

HD hybrid mode places OFDM digital sidebands as ~flat plateaus from ~129-199 kHz on BOTH sides of
the analog carrier, ~20-45 dB below the carrier peak, with a sharp outer edge at the +-200 kHz
channel boundary. This script does NOT decode NRSC-5; it tests for the PRESENCE of that signature
and cross-checks against the metadata's hd_radio flag (currently UNKNOWN for every station, so this
is the IBOC-detection step the metadata asks for).

HONEST SCOPE: a presence signature, not a decode. On the dense US FM grid (200 kHz spacing) a
neighbour's analog skirt sits exactly where a station's own HD shoulder would be, so per-station
verdicts here are adjacent-channel-contaminated and unreliable from PSD alone (see findings.md
section 1 and research/HD_GROUND_TRUTH.md). The decoder-in-the-loop test (hd_decode_attempt.py) is
the authoritative one. Read-only; streams one bounded window.

Run from the project dir:  python scripts/hd_sideband_check.py
"""
import argparse, csv
import numpy as np
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle  # noqa: F401 (kept for optional annotation use)

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--iq", default="data/capture02.sink", help="2-channel interleaved complex64 capture")
ap.add_argument("--fcc", default="data/chicago_fm_station_metadata_erp.csv")
ap.add_argument("--out", default="research/figures/hd_sideband_check.png")
ap.add_argument("--fs", type=float, default=12.5e6, help="assumed sample rate (Hz)")
ap.add_argument("--center", type=float, default=95.5e6, help="capture center frequency (Hz)")
args = ap.parse_args()

FS = args.fs; CENTER = args.center
NFFT = 8192; NSAMP = 1 << 23; START = 1 << 24; df = FS / NFFT

# ---- read one window, ch0 ----
with open(args.iq, "rb") as fh:
    fh.seek(START * 16); raw = np.fromfile(fh, dtype=np.complex64, count=NSAMP * 2)
m = raw.size // 2; raw = raw[:m * 2].reshape(m, 2)
ch0 = np.ascontiguousarray(raw[:, 0]); n = ch0.size

# ---- Welch PSD (fftshifted: index 0..NFFT -> -FS/2..+FS/2) ----
M = n // NFFT; w = np.hanning(NFFT); wnorm = (w ** 2).sum()
seg = ch0[:M * NFFT].reshape(M, NFFT) * w
X = np.fft.fft(seg, axis=1)
psd = (np.abs(X) ** 2).mean(0) / wnorm
psd_sh = np.fft.fftshift(psd)
psd_db = 10 * np.log10(psd_sh + 1e-20)
freqs = (np.arange(NFFT) - NFFT // 2) * df
sm = np.convolve(psd_sh, np.ones(5) / 5, "same")


def off_to_idx(off_hz):
    return int(round(off_hz / df)) + NFFT // 2


# ---- find carriers ----
carriers = []; sepbins = int(200e3 / df)
for i in np.argsort(sm)[::-1]:
    if abs(freqs[i]) > 6.0e6:
        continue
    if all(abs(i - c) > sepbins for c in carriers):
        carriers.append(i)
    if len(carriers) >= 25:
        break
carriers = sorted(carriers)

# ---- FCC truth ----
fcc = []
with open(args.fcc) as f:
    for r in csv.DictReader(f):
        try:
            fcc.append(dict(f=float(r["freq_mhz"]), call=r["callsign"], hd=r.get("hd_radio", "").strip()))
        except (ValueError, KeyError):
            pass


def match(fmhz):
    c = min(fcc, key=lambda s: abs(s["f"] - fmhz))
    return c if abs(c["f"] - fmhz) < 0.12 else None


def band_med(i0, lo_khz, hi_khz):
    out = []
    for sgn in (-1, 1):
        a = i0 + sgn * int(lo_khz * 1e3 / df); b = i0 + sgn * int(hi_khz * 1e3 / df)
        lo, hi = max(min(a, b), 0), min(max(a, b), NFFT - 1)
        if hi > lo:
            out.append(np.median(psd_db[lo:hi]))
    return float(np.mean(out)) if out else float("nan")


rows = []
for i0 in carriers:
    fabs = (CENTER + freqs[i0]) / 1e6
    pk = float(psd_db[max(i0 - 3, 0):i0 + 4].max())
    rows.append(dict(idx=i0, fabs=fabs, pk=pk,
                     core=band_med(i0, 40, 70),        # analog skirt
                     shoulder=band_med(i0, 125, 190),  # HD digital region
                     far=band_med(i0, 235, 290),       # outside channel (may hit a neighbour)
                     iso=min([abs(i0 - j) * df / 1e3 for j in carriers if j != i0] or [999]),
                     st=match(fabs)))

print("Welch PSD, %d segments of %d (%.1f Hz/bin). Shoulder=HD region 125-190kHz, Far=235-290kHz.\n" % (M, NFFT, df))
print(" carrier  call      pk(dBc0) core   shoulder   far    sh-far  iso_kHz   HD?")
for r in sorted(rows, key=lambda r: -r["pk"]):
    st = r["st"]; call = st["call"] if st else "-"
    shf = r["shoulder"] - r["far"]
    flag = "YES" if (shf > 6.0 and r["iso"] > 180 and (r["shoulder"] - r["pk"]) > -48) else ("maybe" if shf > 4.0 else "no")
    print(" %7.3f  %-8s  %6.1f  %6.1f  %7.1f  %6.1f  %6.1f   %5.0f    %s" % (
        r["fabs"], call[:8], r["pk"], r["core"], r["shoulder"], r["far"], shf, r["iso"], flag))

# ---- figure: PSD around the strongest carriers ----
pick = sorted(rows, key=lambda r: -r["pk"])[:6]
fig, axs = plt.subplots(2, 3, figsize=(13, 7))
span = int(260e3 / df)
for ax, r in zip(axs.ravel(), pick):
    i0 = r["idx"]; lo = max(i0 - span, 0); hi = min(i0 + span, NFFT)
    xo = (np.arange(lo, hi) - i0) * df / 1e3
    ax.plot(xo, psd_db[lo:hi] - r["pk"], color="#1f6feb", lw=.8)
    for s in (-1, 1):
        ax.axvspan(s * 125, s * 190, color="#f59e0b", alpha=.15)
    ax.axvline(-200, color="#bbb", ls=":", lw=.7); ax.axvline(200, color="#bbb", ls=":", lw=.7)
    st = r["st"]; call = st["call"] if st else "?"
    ax.set_title("%.1f MHz  %s\nshoulder-far=%.1f dB  iso=%.0f kHz" % (
        r["fabs"], call, r["shoulder"] - r["far"], r["iso"]), fontsize=8)
    ax.set_xlabel("offset from carrier (kHz)", fontsize=7)
    ax.set_ylabel("dBc", fontsize=7); ax.set_ylim(-70, 2); ax.grid(alpha=.3); ax.tick_params(labelsize=6)
fig.suptitle("HD Radio (IBOC) digital-sideband check -- shaded = +-125..190 kHz HD region; dotted = +-200 kHz channel edge", fontsize=10)
fig.tight_layout()
fig.savefig(args.out, dpi=140); print("\nsaved", args.out)
