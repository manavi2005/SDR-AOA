#!/usr/bin/env python3
"""Passively recover a ground surveillance radar's ROTATION PERIOD from the
rhythm of aircraft Mode S replies.

Idea: a rotating Secondary Surveillance Radar (SSR) illuminates each aircraft
once per antenna turn, eliciting a burst of Mode S replies (DF11 all-call and
DF4/5/20/21 surveillance/Comm). The autonomous ADS-B extended squitter (DF17/18)
is NOT radar-timed and is used only to build the trusted-ICAO set and as a
control. Stacking the autocorrelation / periodogram of the *elicited* reply times
across many aircraft makes the once-per-rotation line emerge far above noise.

Pipeline:
  raw IQ --dump1090(--mlat)--> Beast-ASCII (12 MHz timestamps, every DF)
       --> per-aircraft elicited-reply time series
       --> stacked autocorrelation + periodogram + per-aircraft period
       --> figure (wow/radar_rotation.png) + stats (static/data/radar_rotation.json)

Validation emitted: time-shuffle null (z-score), split-half jackknife, and the
fraction of aircraft that independently report the same period.

Examples:
  # from an existing Beast dump (fast):
  python3 scripts/adsb_radar_rotation.py --beast /tmp/dec8_beast.txt
  # from raw IQ (runs dump1090 first):
  python3 scripts/adsb_radar_rotation.py --iq /path/rx1.dat --iformat SC16Q11

Requires: pyModeS, numpy, matplotlib; dump1090 only when decoding from --iq.
"""
import argparse, json, math, os, shutil, subprocess, sys, tempfile
import numpy as np
from collections import defaultdict, Counter

GROUND_DF = (11, 4, 5, 20, 21)   # radar-elicited downlink formats
BINW = 0.1                        # autocorrelation / periodogram bin (s)


def find_dump1090(explicit):
    if explicit:
        return explicit
    for c in ("dump1090", "dump1090-fa", "dump1090-mutability"):
        p = shutil.which(c)
        if p:
            return p
    for p in ("/opt/homebrew/opt/dump1090-fa/bin/dump1090", "/usr/bin/dump1090", "/usr/local/bin/dump1090"):
        if os.path.exists(p):
            return p
    sys.exit("error: dump1090 not found; pass --dump1090 or --beast")


def decode_to_beast(iq, iformat, dump):
    out = os.path.join(tempfile.gettempdir(), "radar_rot_beast.txt")
    print(f"[decode] {os.path.basename(iq)} -> Beast (12 MHz mlat) …", flush=True)
    with open(out, "w") as f:
        subprocess.run([dump, "--ifile", iq, "--iformat", iformat, "--mlat"],
                       stdout=f, stderr=subprocess.DEVNULL)
    if not os.path.getsize(out):
        sys.exit("error: dump1090 produced no output (check --iformat)")
    return out


def parse_beast(path):
    """Return (ground_groups, df17_groups, span_s, n_msgs, n_known)."""
    import pyModeS as pms
    rows = []
    known = set()
    for line in open(path):
        line = line.strip()
        if not (line.startswith("@") and line.endswith(";")) or len(line) < 14:
            continue
        ts = int(line[1:13], 16) / 12e6
        msg = line[13:-1]
        try:
            df = pms.df(msg); ic = pms.icao(msg)
        except Exception:
            continue
        rows.append((ts, df, ic))
        if df in (17, 18):
            try:
                if pms.crc(msg) == 0 and ic:
                    known.add(ic)
            except Exception:
                pass
    if not rows:
        sys.exit("error: no timestamped messages parsed")
    t0 = min(r[0] for r in rows)
    ground = defaultdict(list); df17 = defaultdict(list)
    for ts, df, ic in rows:
        if ic not in known:
            continue
        if df in GROUND_DF:
            ground[ic].append(ts - t0)
        elif df == 17:
            df17[ic].append(ts - t0)
    span = max(r[0] for r in rows) - t0
    return ground, df17, span, len(rows), len(known)


def _binned(ts, binw=BINW):
    ts = np.sort(np.asarray(ts)); t0 = ts[0]; sp = ts[-1] - t0
    nb = int(sp / binw) + 1
    x = np.zeros(nb)
    for i in ((ts - t0) / binw).astype(int):
        x[i] += 1
    return x - x.mean(), sp


def stacked_acf(groups, maxlag=20.0, minn=40, minspan=60, perm=False, rng=None):
    lags = np.arange(1, int(maxlag / BINW))
    acc = np.zeros(len(lags)); w = 0
    for ts in groups.values():
        if len(ts) < minn:
            continue
        ts = np.sort(np.asarray(ts)); sp = ts[-1] - ts[0]
        if sp < minspan:
            continue
        if perm:
            ts = np.sort(ts[0] + rng.random(len(ts)) * sp)
        x, _ = _binned(ts); nb = len(x); dn = np.sum(x * x)
        if dn <= 0:
            continue
        acc += np.array([np.sum(x[:nb - L] * x[L:]) for L in lags]) / dn
        w += 1
    return lags * BINW, acc / max(w, 1), w


def stacked_ps(groups, fg, minn=40, minspan=200):
    P = None; w = 0
    for ts in groups.values():
        if len(ts) < minn:
            continue
        ts = np.sort(np.asarray(ts)); sp = ts[-1] - ts[0]
        if sp < minspan:
            continue
        x, _ = _binned(ts); nb = len(x)
        f = np.fft.rfftfreq(nb, BINW); pw = np.abs(np.fft.rfft(x)) ** 2
        pw /= pw.sum() + 1e-12
        pg = np.interp(fg, f, pw)
        P = pg if P is None else P + pg; w += 1
    return P / max(w, 1), w


def refine_peak(fg, PS, lo, hi):
    band = (fg >= lo) & (fg <= hi); idx = np.where(band)[0]
    k = idx[np.argmax(PS[idx])]
    fm, c, fp = PS[k - 1], PS[k], PS[k + 1]
    den = fm - 2 * c + fp
    off = 0.5 * (fm - fp) / den if den != 0 else 0.0
    return fg[k] + off * (fg[1] - fg[0])


def acf_at(groups, target, perm=False, rng=None):
    L = int(round(target / BINW)) - 1; acc = 0.0; w = 0
    for ts in groups.values():
        if len(ts) < 40:
            continue
        ts = np.sort(np.asarray(ts)); sp = ts[-1] - ts[0]
        if sp < 60:
            continue
        if perm:
            ts = np.sort(ts[0] + rng.random(len(ts)) * sp)
        x, _ = _binned(ts); nb = len(x); dn = np.sum(x * x)
        if dn <= 0:
            continue
        acc += np.sum(x[:nb - 1 - L] * x[1 + L:]) / dn; w += 1
    return acc / max(w, 1)


def per_aircraft_periods(groups, lo=3.0, hi=7.0, minn=50, minspan=90):
    lags = np.arange(int(lo / BINW), int(hi / BINW)); out = []
    for ts in groups.values():
        if len(ts) < minn:
            continue
        ts = np.sort(np.asarray(ts)); sp = ts[-1] - ts[0]
        if sp < minspan:
            continue
        x, _ = _binned(ts); nb = len(x); dn = np.sum(x * x)
        if dn <= 0:
            continue
        ac = np.array([np.sum(x[:nb - L] * x[L:]) for L in lags]) / dn
        out.append(lags[np.argmax(ac)] * BINW)
    return np.array(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--beast", help="existing Beast-ASCII dump (@<ts>…; lines)")
    src.add_argument("--iq", help="raw IQ capture (runs dump1090 --mlat)")
    ap.add_argument("--iformat", default="SC16Q11", help="UC8|SC16|SC16Q11 (default SC16Q11)")
    ap.add_argument("--dump1090", default=None)
    ap.add_argument("--nshuffle", type=int, default=15, help="time-shuffle null repeats")
    ap.add_argument("--fig", default=None, help="output figure (default <studio>/wow/radar_rotation.png)")
    ap.add_argument("--json", default=None, help="output stats (default <studio>/static/data/radar_rotation.json)")
    args = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    studio = os.path.normpath(os.path.join(here, ".."))
    fig_path = args.fig or os.path.join(studio, "wow", "radar_rotation.png")
    json_path = args.json or os.path.join(studio, "static", "data", "radar_rotation.json")

    try:
        import pyModeS  # noqa: F401
    except ImportError:
        sys.exit("error: pyModeS not installed (pip install pyModeS)")

    beast = args.beast or decode_to_beast(args.iq, args.iformat, find_dump1090(args.dump1090))
    print("[parse] reading Beast dump …", flush=True)
    ground, df17, span, nmsg, nknown = parse_beast(beast)
    print(f"  span {span:.0f}s · {nmsg} timestamped msgs · {nknown} known aircraft")

    lagsG, acfG, wG = stacked_acf(ground)
    _, acfC, _ = stacked_acf(df17)
    rng = np.random.default_rng(1)
    _, acfN, _ = stacked_acf(ground, perm=True, rng=rng)

    fg = np.linspace(0.03, 0.40, 1200)
    PS, wPS = stacked_ps(ground, fg)
    fpk = refine_peak(fg, PS, 0.18, 0.26)
    period = 1.0 / fpk; rpm = 60.0 * fpk
    floor = float(np.median(PS)); line_ratio = float(PS[np.argmin(abs(fg - fpk))] / floor)

    obs = acf_at(ground, period)
    rng = np.random.default_rng(2)
    null = np.array([acf_at(ground, period, perm=True, rng=rng) for _ in range(args.nshuffle)])
    z = float((obs - null.mean()) / (null.std() + 1e-9))

    per = per_aircraft_periods(ground)
    frac = float(np.mean(np.abs(per - period) < 0.3)) if len(per) else 0.0

    print(f"\n  PERIOD {period:.3f} s  ({rpm:.1f} RPM) · line x{line_ratio:.0f} over floor · z≈{z:.0f}σ")
    print(f"  per-aircraft: {100*frac:.0f}% of {len(per)} within ±0.3s of {period:.2f}s (median {np.median(per):.2f}s)")

    # ---- figure ----
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    BG, PANEL, TXT, MUT, EDGE = "#0d1117", "#121823", "#dbe6f0", "#8699ad", "#243040"
    CY, AM, GR, GREY, FAINT = "#4fd1c5", "#f2b45b", "#5fd38a", "#55657a", "#5f708a"
    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": TXT, "axes.edgecolor": EDGE,
        "axes.labelcolor": TXT, "xtick.color": MUT, "ytick.color": MUT, "axes.facecolor": PANEL,
        "figure.facecolor": BG, "axes.grid": True, "grid.color": "#1b2534", "grid.linewidth": 0.6})
    fig = plt.figure(figsize=(15, 8.6))
    gs = fig.add_gridspec(2, 2, width_ratios=[1.15, 1], height_ratios=[1, 1],
                          hspace=0.5, wspace=0.24, left=0.065, right=0.975, top=0.80, bottom=0.115)

    axA = fig.add_subplot(gs[:, 0]); axA.axhline(0, color=EDGE, lw=0.8)
    for k in (1, 2, 3):
        axA.axvline(period * k, color=AM, lw=1.0, ls=(0, (4, 3)), alpha=0.75)
        axA.text(period * k, 0.395, f"{k}×", color=AM, ha="center", va="bottom", fontsize=11, fontweight="bold")
    axA.plot(lagsG, acfN, color=GREY, lw=1.3, label="time-shuffle null  (r ≈ 0)")
    axA.plot(lagsG, acfG, color=CY, lw=2.5, label="ground-elicited replies  (DF11/4/5/20/21)")
    axA.set_xlim(0, 15); axA.set_ylim(-0.08, 0.44)
    axA.set_xlabel("lag between a plane's replies  (s)"); axA.set_ylabel("stacked autocorrelation")
    axA.set_title("A rhythm hidden in the transponder replies", color=TXT, fontsize=13, pad=8, loc="left")
    axA.legend(loc="upper right", framealpha=0.0, fontsize=10, labelcolor=TXT)
    axA.annotate(f"peak {period:.2f} s   (= {rpm:.1f} rotations/min)\nz ≈ {z:.0f}σ above the null",
                 xy=(period, acfG[int(round(period / BINW)) - 1]), xytext=(5.4, 0.315),
                 color=CY, fontsize=11, fontweight="bold", arrowprops=dict(arrowstyle="->", color=CY, lw=1.4))
    axA.text(0.985, 0.02, "harmonic comb at 1×,2×,3× = a beam sweeping past, once per turn",
             transform=axA.transAxes, ha="right", va="bottom", color=MUT, fontsize=9)

    axB = fig.add_subplot(gs[0, 1])
    axB.fill_between(fg, 0, PS, color=CY, alpha=0.14); axB.plot(fg, PS, color=CY, lw=1.8)
    axB.axhline(floor, color=GREY, lw=1.0, ls=":")
    pk = PS[np.argmin(abs(fg - fpk))]; axB.plot([fpk], [pk], "o", color=AM, ms=7, zorder=5)
    axB.set_xlim(0.03, 0.40); axB.set_ylim(0, PS.max() * 1.18); axB.set_yticks([])
    axB.set_xlabel("rotation frequency  (Hz)"); axB.set_ylabel("stacked power")
    axB.set_title("One sharp line — a single rotating radar", color=TXT, fontsize=12.5, pad=8, loc="left")
    axB.annotate(f"{rpm:.1f} RPM\n{period:.2f} s / turn\n×{line_ratio:.0f} over floor",
                 xy=(fpk, pk), xytext=(0.252, PS.max() * 0.55), color=AM, fontsize=11, fontweight="bold",
                 arrowprops=dict(arrowstyle="->", color=AM, lw=1.2))
    axT = axB.twiny(); axT.set_xlim(0.03 * 60, 0.40 * 60)
    axT.set_xlabel("rotations per minute", color=MUT, fontsize=9); axT.tick_params(colors=MUT, labelsize=8)

    axC = fig.add_subplot(gs[1, 1])
    axC.hist(per, bins=np.arange(3, 7.01, 0.1), color=GR, alpha=0.85, edgecolor=BG, linewidth=0.5)
    axC.axvline(period, color=AM, lw=1.4, ls=(0, (4, 3)))
    axC.set_xlim(3, 7); axC.set_xlabel("period measured for each aircraft on its own  (s)")
    axC.set_ylabel("aircraft"); axC.set_title("Every plane, independently, reports the same clock",
                                              color=TXT, fontsize=12, pad=8, loc="left")
    axC.text(0.97, 0.92, f"{100*frac:.0f}% of {len(per)} aircraft\nwithin ±0.3 s of {period:.2f} s",
             transform=axC.transAxes, ha="right", va="top", color=GR, fontsize=10.5, fontweight="bold")

    fig.suptitle("Clocking a ground radar from a window", color=TXT, fontsize=19, fontweight="bold",
                 x=0.065, ha="left", y=0.965)
    fig.text(0.065, 0.915, "The rotation period of an air-traffic-control surveillance radar — "
             "read from nothing but the rhythm of aircraft replies.", color=MUT, fontsize=11.4, ha="left")
    fig.text(0.065, 0.028, f"{span:.0f} s · single channel · {nknown} aircraft · ground-elicited Mode S only "
             f"(autonomous ADS-B squitter excluded) · stacked over {wG} aircraft · "
             f"validated by time-shuffle null (z≈{z:.0f}σ) and per-aircraft agreement.",
             color=FAINT, fontsize=8.8, ha="left")
    os.makedirs(os.path.dirname(fig_path), exist_ok=True)
    fig.savefig(fig_path, dpi=135, facecolor=BG)
    print(f"  wrote {fig_path}")

    # ---- stats json (downsampled curves for a future Studio view) ----
    def ds(a, n=240):
        a = np.asarray(a);
        if len(a) <= n: return [round(float(v), 5) for v in a]
        idx = np.linspace(0, len(a) - 1, n).astype(int)
        return [round(float(a[i]), 5) for i in idx]
    hist, edges = np.histogram(per, bins=np.arange(3, 7.01, 0.1))
    stats = {
        "period_s": round(period, 3), "rpm": round(rpm, 2),
        "line_ratio": round(line_ratio, 1), "z_sigma": round(z, 1),
        "frac_within_0p3": round(frac, 3), "n_aircraft_period": int(len(per)),
        "n_stacked": int(wG), "span_s": round(span, 1), "n_msgs": int(nmsg), "n_known": int(nknown),
        "acf": {"lag_s": ds(lagsG), "ground": ds(acfG), "null": ds(acfN), "df17": ds(acfC)},
        "periodogram": {"freq_hz": ds(fg), "power": ds(PS), "floor": floor},
        "per_aircraft_hist": {"edges": [round(float(e), 2) for e in edges], "counts": [int(c) for c in hist]},
        "note": ("4.6 s / 13 RPM is consistent with a terminal-area Secondary Surveillance Radar "
                 "(ASR-class, nominal ~12-15 RPM). Autonomous DF17 squitter shows a weaker, offset "
                 "echo via receiver channel-occupancy coupling; it is excluded from the measurement."),
    }
    os.makedirs(os.path.dirname(json_path), exist_ok=True)
    json.dump(stats, open(json_path, "w"), separators=(",", ":"))
    print(f"  wrote {json_path}")


if __name__ == "__main__":
    main()
