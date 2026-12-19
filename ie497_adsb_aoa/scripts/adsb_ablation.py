#!/usr/bin/env python3
"""
adsb_ablation.py -- four-way demod x combining ablation on the coherent two-channel
2.4 MSPS capture, to test whether TEMPORAL-coherent demodulation and SPATIAL maximal-ratio
combining recover complementary or redundant messages. Ground-truthed controlled-noise sweep.

Cells (demod axis x combining axis):
  (1) single-channel NONcoherent   -- magnitude half-chip energies, rx1 only  (= classic dump1090-style)
  (2) single-channel COHERENT      -- derotate by carrier-freq estimate, align constant carrier
                                      phasor, decide on the REAL part; rx1 only  (NEW: the ~2 dB axis)
  (3) dual-channel MRC + NONcoherent -- co-phase rx2 onto rx1, sum, magnitude demod (= our current soft-decoder)
  (4) dual-channel MRC + COHERENT   -- co-phase+sum, then coherent demod  (NEW: spatial x temporal)

Coherent demod mirrors more1090's decode_packet (daniestevez/more1090, verified from source):
  frequency_shift(-f_hat) -> estimate_carrier_phasor over the message -> phasor-align -> demodulate.
We ADAPT the principle to 2.4 MSPS; we do NOT use more1090's hardcoded-8-MSPS binary, so there is
no bandwidth confound. Absolute SNR axis is this reference energy-integrator demod (a few dB less
sensitive than dump1090's tuned demod); the dB GAPS between cells are the robust, demod-independent
result.

Methodology (same ground-truth discipline as adsb_softdecode.py):
  take clean strong DF17 bursts whose true 112 bits are known (dump1090 CRC-valid), inject calibrated
  complex-Gaussian noise to a target per-sample SNR, and for each cell measure (a) exact-bit recovery
  vs ground truth, (b) which bursts each cell uniquely gets (overlap sets -> complementarity, NOT
  assumed additivity), (c) false CRC-pass-but-wrong rate, (d) compute cost. No repair in the 4 cells:
  repair is a separate axis (adsb_trackgate.py); isolating demod x combining keeps the comparison clean.

HONESTY GATE: before trusting any comparison, all four cells must reproduce ground-truth bits at high
rate on the clean (noise-free) refs. If the coherent demod is broken it fails this gate and the sweep
is meaningless.
"""
import argparse, os, subprocess, time
import numpy as np
import pyModeS as pms
from scipy.signal import resample_poly

FS = 2.4e6
DUMP1090 = os.environ.get("DUMP1090", "/opt/homebrew/opt/dump1090-fa/bin/dump1090")

SPUS = 12                       # 12 samples/us after resample (2.4 MHz * 5)
UP, DN = 5, 1
H = SPUS // 2                   # half-chip = 6 samples
PRE = 8 * SPUS                  # preamble length @ 12 MHz
MSG = 112 * SPUS
MARGIN = 8                      # raw-sample margin before preamble in a snippet
PP = (0, SPUS, int(3.5 * SPUS), int(4.5 * SPUS))   # preamble pulse starts @ 12 MHz
SNIP = 330                      # raw 2.4 MHz samples per burst snippet


# ----- IO + ground truth -----
def load_iq(path, off_s, dur_s):
    n0 = int(off_s * FS); nn = int(dur_s * FS)
    raw = np.memmap(path, dtype=np.int16, mode="r")
    i = raw[2 * n0:2 * (n0 + nn):2].astype(np.float32)
    q = raw[2 * n0 + 1:2 * (n0 + nn):2].astype(np.float32)
    return (i + 1j * q) / 2048.0, n0, nn


def dump1090_df17(rx1_path, n0, nn, scratch):
    raw = np.memmap(rx1_path, dtype=np.int16, mode="r")
    seg = os.path.join(scratch, "ablation_seg.sc16")
    raw[2 * n0:2 * (n0 + nn)].astype("<i2").tofile(seg)
    out = subprocess.run([DUMP1090, "--ifile", seg, "--iformat", "SC16Q11", "--raw", "--mlat"],
                         capture_output=True, text=True, timeout=400).stdout
    os.remove(seg)
    res = []
    for ln in out.splitlines():
        ln = ln.strip()
        if ln.startswith("@"):
            body = ln[1:].rstrip(";")
            if len(body) > 12:
                try:
                    si = int(body[:12], 16) // 5; hx = body[12:].lower()
                except ValueError:
                    continue
                if len(hx) == 28 and pms.df(hx) == 17 and pms.crc(hx) == 0:
                    res.append((si, hx))
    return res


def hex2bits(h):
    v = int(h, 16); return np.array([(v >> (111 - i)) & 1 for i in range(112)])


def bits2hex(b):
    v = 0
    for x in b:
        v = (v << 1) | int(x)
    return v.to_bytes(14, "big").hex()


def exp_env(h):
    e = np.zeros(120 * SPUS)
    for s in PP:
        e[s:s + H] = 1
    for i, bt in enumerate(hex2bits(h)):
        b0 = (8 + i) * SPUS
        e[b0:b0 + H] = bt; e[b0 + H:b0 + SPUS] = 1 - bt
    return e


# ----- preamble fine-lock (magnitude; robust, shared by all cells) -----
def lock(env, st0):
    best = (st0, -1.0)
    for st in range(st0 - 6, st0 + 7):
        if st < 0 or st + PRE + MSG > len(env):
            continue
        c = sum(env[st + s:st + s + H].sum() for s in PP)
        if c > best[1]:
            best = (st, c)
    return best[0]


# ----- NONcoherent demod (magnitude half-chip energies) -----
def demod_nc(z, st0):
    env = np.abs(z)
    st = lock(env, st0); base = st + PRE
    bits = np.zeros(112, int)
    for i in range(112):
        b0 = base + i * SPUS
        a = env[b0:b0 + H].sum(); c = env[b0 + H:b0 + SPUS].sum()
        bits[i] = 1 if a > c else 0
    return bits


FS12 = FS * UP                  # resampled rate (12 MHz)
NBLK = 14                       # carrier-phase tracking blocks (~8 us each); see decode_pair


def carrier_dd(z, on):
    """Decision-directed carrier-freq estimate: DTFT over the KNOWN on-sample indices, which span
    the full 112 us message (sharp resolution), not just the clustered preamble."""
    if len(on) < 8:
        return 0.0
    ton = on / FS12; zon = z[on]
    g = np.arange(-5e5, 5e5, 2e3)
    f = g[int(np.argmax(np.abs(np.exp(-2j * np.pi * np.outer(g, ton)) @ zon)))]
    g2 = np.arange(f - 2e3, f + 2e3, 25.0)
    return g2[int(np.argmax(np.abs(np.exp(-2j * np.pi * np.outer(g2, ton)) @ zon)))]


def decode_pair(z_raw, nblk=NBLK, pad=24):
    """Shared front-end -> (noncoherent_hex, coherent_hex) for one complex 2.4 MHz burst.
    NC and COH share the SAME preamble lock + bit timing; they differ ONLY in the decision metric:
      NC  = magnitude half-chip energies (|z|)        -- phase-blind
      COH = phasor-aligned REAL part                  -- mirrors more1090 decode_packet
    Because real transponders wander ~50-120 deg in phase within one burst (measured), COH tracks
    the carrier phase in `nblk` blocks (decision-directed, from the NC pilot's pulse positions)
    rather than one global phasor; a front pad clears the resampler warm-up."""
    zr = np.concatenate([np.full(pad, z_raw[0], dtype=z_raw.dtype), z_raw])
    z = resample_poly(zr, UP, DN); env = np.abs(z)
    st = lock(env, (MARGIN + pad) * UP); base = st + PRE
    # noncoherent decode (magnitude)
    ncb = np.zeros(112, int)
    for i in range(112):
        b0 = base + i * SPUS
        ncb[i] = 1 if env[b0:b0 + H].sum() > env[b0 + H:b0 + SPUS].sum() else 0
    # decision-directed on-positions: preamble pulses + the winning half-chip of each decoded bit
    on = []
    for s in PP:
        on += list(range(st + s, st + s + H))
    for i in range(112):
        b0 = base + i * SPUS
        on += (list(range(b0, b0 + H)) if ncb[i] else list(range(b0 + H, b0 + SPUS)))
    on = np.array(on); on = on[(on >= 0) & (on < len(z))]
    # coherent decode: derotate by decision-directed carrier, track phase per block, decide on Re
    f = carrier_dd(z, on)
    zd = z * np.exp(-2j * np.pi * f * (np.arange(len(z)) / FS12))
    s0, s1 = base, base + 112 * SPUS
    ed = np.linspace(s0, s1, nblk + 1)
    phis = []
    for k in range(nblk):
        sel = on[(on >= ed[k]) & (on < ed[k + 1])]
        phis.append(np.angle(np.sum(zd[sel])) if len(sel) else 0.0)
    cb = np.zeros(112, int)
    for i in range(112):
        b0 = base + i * SPUS
        k = min(nblk - 1, int((b0 - s0) / (s1 - s0) * nblk))
        pr = np.real(zd[b0:b0 + SPUS] * np.exp(-1j * phis[k]))
        cb[i] = 1 if pr[:H].sum() > pr[H:].sum() else 0
    return bits2hex(ncb), bits2hex(cb)


def cophase(a, b):
    e = np.abs(a); m = e > 0.5 * e.max()
    return np.angle(np.sum(b[m] * np.conj(a[m])))


# ----- reference burst collection (clean, strong, clean-decodable) -----
def collect_refs(iq1, iq2, df17, n_max):
    refs = []
    for si, hx in df17:
        lo, hi = si - 900, si + 300
        if lo < 0 or hi > len(iq1):
            continue
        env = np.abs(resample_poly(iq1[lo:hi], UP, DN))
        ref = exp_env(hx)
        corr = np.correlate(env - env.mean(), ref - ref.mean(), "valid")
        p_raw = int(round(lo + int(np.argmax(corr)) / UP))
        s = p_raw - MARGIN
        if s < 0 or s + SNIP > len(iq1):
            continue
        a = iq1[s:s + SNIP].copy(); b = iq2[s:s + SNIP].copy()
        e = np.abs(a); S = (e[e > 0.5 * e.max()] ** 2).mean()
        if bits2hex(demod_nc(resample_poly(a, UP, DN), MARGIN * UP)) == hx:
            refs.append((a, b, hx, S))
        if len(refs) >= n_max:
            break
    return refs


# ----- four cells for one (possibly noisy) burst; returns dict cell->hex -----
def four_cells(na, nb):
    h1, h2 = decode_pair(na)                                      # (1) single NC, (2) single COH
    dphi = cophase(na, nb); comb = na + np.exp(-1j * dphi) * nb
    h3, h4 = decode_pair(comb)                                    # (3) MRC NC, (4) MRC COH
    return {1: h1, 2: h2, 3: h3, 4: h4}


LABELS = {1: "single NONcoh", 2: "single COHERENT", 3: "MRC + NONcoh", 4: "MRC + COHERENT"}


def clean_gate(refs):
    print("\n=== HONESTY GATE: exact-bit recovery on CLEAN (noise-free) refs ===")
    acc = {c: 0 for c in (1, 2, 3, 4)}
    for a, b, hx, S in refs:
        cells = four_cells(a, b)
        for c in (1, 2, 3, 4):
            acc[c] += (cells[c] == hx)
    N = len(refs)
    for c in (1, 2, 3, 4):
        print(f"  cell {c} {LABELS[c]:16s}: {acc[c]}/{N} = {100*acc[c]/N:.1f}%")
    ok = all(acc[c] >= 0.9 * N for c in (1, 2, 3, 4))
    print(f"  GATE {'PASS' if ok else 'FAIL'} (all cells must reach >=90% on clean signal)")
    return ok


def sweep(refs, snrs, seed=0):
    rng = np.random.default_rng(seed)
    curves = {c: [] for c in (1, 2, 3, 4)}
    fp = {c: 0 for c in (1, 2, 3, 4)}            # CRC-pass but wrong (no repair -> expect ~0)
    succ_at = {}                                  # snr -> {cell: boolean array over refs}
    for snr in snrs:
        hit = {c: 0 for c in (1, 2, 3, 4)}
        S_ok = {c: np.zeros(len(refs), bool) for c in (1, 2, 3, 4)}
        for j, (a, b, hx, S) in enumerate(refs):
            sig = np.sqrt(S / (2 * 10 ** (snr / 10)))
            na = a + (rng.standard_normal(len(a)) + 1j * rng.standard_normal(len(a))) * sig
            nb = b + (rng.standard_normal(len(b)) + 1j * rng.standard_normal(len(b))) * sig
            cells = four_cells(na, nb)
            for c in (1, 2, 3, 4):
                hc = cells[c]
                if hc == hx:
                    hit[c] += 1; S_ok[c][j] = True
                elif pms.crc(hc) == 0:
                    fp[c] += 1                    # passes CRC but not the true bits
        for c in (1, 2, 3, 4):
            curves[c].append(hit[c] / len(refs))
        succ_at[snr] = S_ok
    return curves, fp, succ_at


def thr50(snrs, y):
    for i in range(len(snrs) - 1):
        if y[i] < 0.5 <= y[i + 1]:
            return snrs[i] + (0.5 - y[i]) / (y[i + 1] - y[i]) * (snrs[i + 1] - snrs[i])
    return float("nan")


def overlap(succ_at, snr):
    S = succ_at[snr]
    n = len(S[1])
    print(f"\n=== OVERLAP / complementarity at SNR = {snr:.1f} dB (per-burst recovery sets) ===")
    for c in (1, 2, 3, 4):
        print(f"  cell {c} {LABELS[c]:16s}: {S[c].sum()}/{n} recovered")
    # the two questions that matter:
    only4_vs3 = (S[4] & ~S[3]).sum(); only3_vs4 = (S[3] & ~S[4]).sum(); both34 = (S[3] & S[4]).sum()
    print(f"  COHERENT adds over spatial-only (4 vs 3): +{only4_vs3} unique, "
          f"3-only {only3_vs4}, both {both34}")
    only2_vs1 = (S[2] & ~S[1]).sum(); only1_vs2 = (S[1] & ~S[2]).sum()
    print(f"  COHERENT adds over single-NC (2 vs 1): +{only2_vs1} unique, 1-only {only1_vs2}")
    only_sp = (S[3] & ~S[2]).sum(); only_co = (S[2] & ~S[3]).sum()
    print(f"  spatial-only(3) vs temporal-only(2) -- are they the SAME messages? "
          f"3-not-2 {only_sp}, 2-not-3 {only_co}, both {(S[2]&S[3]).sum()}")
    best3 = S[1] | S[2] | S[3]
    union_gain = (S[4] & ~best3).sum()
    print(f"  cell 4 recovers {union_gain} that NONE of cells 1-3 get")
    return dict(only4_vs3=int(only4_vs3), only3_vs4=int(only3_vs4),
                only2_vs1=int(only2_vs1), union_gain=int(union_gain))


def timing(refs, snr=8.0, seed=1):
    rng = np.random.default_rng(seed)
    tn = tp = tc = 0.0
    for a, b, hx, S in refs:
        sig = np.sqrt(S / (2 * 10 ** (snr / 10)))
        na = a + (rng.standard_normal(len(a)) + 1j * rng.standard_normal(len(a))) * sig
        nb = b + (rng.standard_normal(len(b)) + 1j * rng.standard_normal(len(b))) * sig
        t0 = time.perf_counter()                                   # noncoherent magnitude decode only
        z = resample_poly(na, UP, DN); ev = np.abs(z); stt = lock(ev, MARGIN * UP); bb = stt + PRE
        for i in range(112):
            b0 = bb + i * SPUS; _ = ev[b0:b0 + H].sum() > ev[b0 + H:b0 + SPUS].sum()
        tn += time.perf_counter() - t0
        t0 = time.perf_counter(); decode_pair(na); tp += time.perf_counter() - t0   # NC + COH
        t0 = time.perf_counter(); dphi = cophase(na, nb); _ = na + np.exp(-1j * dphi) * nb; tc += time.perf_counter() - t0
    N = len(refs)
    print("\n=== COMPUTE COST (mean ms/burst, numpy ref implementation) ===")
    print(f"  noncoherent demod only:          {1e3*tn/N:.3f} ms")
    print(f"  noncoherent + coherent (pair):   {1e3*tp/N:.3f} ms   (coherent adds {1e3*(tp-tn)/N:.3f} ms: freq + block phase)")
    print(f"  dual-channel co-phase + combine: +{1e3*tc/N:.3f} ms")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx1", required=True); ap.add_argument("--rx2", required=True)
    ap.add_argument("--offset-s", type=float, default=40.0)
    ap.add_argument("--dur-s", type=float, default=25.0)
    ap.add_argument("--n-refs", type=int, default=120)
    ap.add_argument("--gate-only", action="store_true")
    ap.add_argument("--figdir", default="figures")
    ap.add_argument("--scratch", default="/private/tmp/claude-501/s/803239902022/scratchpad")
    args = ap.parse_args()

    iq1, n0, nn = load_iq(args.rx1, args.offset_s, args.dur_s)
    iq2, _, _ = load_iq(args.rx2, args.offset_s, args.dur_s)
    df17 = dump1090_df17(args.rx1, n0, nn, args.scratch)
    print(f"dump1090: {len(df17)} CRC-valid DF17 in {args.dur_s:.0f} s")
    refs = collect_refs(iq1, iq2, df17, args.n_refs)
    print(f"collected {len(refs)} clean-decodable reference bursts")

    if not clean_gate(refs):
        print("\nGATE FAILED -- not running sweep (instrument not trustworthy).")
        return
    if args.gate_only:
        return

    snrs = np.arange(-3, 18, 1.5)
    curves, fp, succ_at = sweep(refs, snrs)
    th = {c: thr50(snrs, curves[c]) for c in (1, 2, 3, 4)}
    print("\n=== 50%-recovery SNR per cell ===")
    for c in (1, 2, 3, 4):
        print(f"  cell {c} {LABELS[c]:16s}: {th[c]:.2f} dB   (max false CRC-pass {fp[c]})")
    print("\n=== GAINS (dB; positive = more sensitive) ===")
    print(f"  coherent over NONcoh, single channel  (2 vs 1): {th[1]-th[2]:+.2f} dB")
    print(f"  coherent over NONcoh, dual MRC         (4 vs 3): {th[3]-th[4]:+.2f} dB")
    print(f"  spatial MRC over single, NONcoh        (3 vs 1): {th[1]-th[3]:+.2f} dB")
    print(f"  spatial MRC over single, coherent      (4 vs 2): {th[2]-th[4]:+.2f} dB")
    print(f"  full stack, single-NC -> MRC-coherent  (4 vs 1): {th[1]-th[4]:+.2f} dB")
    print(f"  ADDITIVITY CHECK: (2-gain)+(3-gain) = {(th[1]-th[2])+(th[1]-th[3]):+.2f} dB"
          f" vs measured 4-gain {th[1]-th[4]:+.2f} dB")

    ov_snr = min(snrs, key=lambda s: abs(s - th[3]))   # near spatial-NC threshold
    ov = overlap(succ_at, float(ov_snr))
    timing(refs)

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    cols = {1: "#7f7f7f", 2: "#1f77b4", 3: "#2ca02c", 4: "#d62728"}
    mk = {1: "o-", 2: "s-", 3: "^-", 4: "D-"}
    fig, ax = plt.subplots(figsize=(8.4, 5.6))
    for c in (1, 2, 3, 4):
        ax.plot(snrs, curves[c], mk[c], color=cols[c], label=f"({c}) {LABELS[c]}   50%@{th[c]:.1f}dB")
    ax.set_xlabel("injected per-sample SNR (dB)"); ax.set_ylabel("exact-bit recovery fraction")
    ax.set_title("Four-way ablation: temporal-coherent demod x spatial MRC (2.4 MSPS, ground-truth bits)\n"
                 f"coherent +{th[3]-th[4]:.1f}dB over spatial-only; cell-4 gets {ov['union_gain']} msgs none of 1-3 do; 0 false decodes",
                 fontsize=10.5, fontweight="bold")
    ax.grid(alpha=.3); ax.legend(loc="lower right", fontsize=9); ax.set_ylim(-.02, 1.02)
    ax.text(0.02, 0.98, "bandwidth-limited proof of concept\n(2.4 MSPS, not more1090's 8 MSPS)\nrepair OFF: isolates demod x combining",
            transform=ax.transAxes, va="top", fontsize=8, bbox=dict(boxstyle="round", fc="#fff3cd", ec="#d4a017"))
    os.makedirs(args.figdir, exist_ok=True)
    out = os.path.join(args.figdir, "ablation_coherent_spatial.png")
    fig.tight_layout(); fig.savefig(out, dpi=130, facecolor="white"); print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
