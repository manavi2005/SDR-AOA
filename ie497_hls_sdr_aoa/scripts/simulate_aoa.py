#!/usr/bin/env python3
"""
simulate_aoa.py — ground-truth simulator + validation harness for the SDR AoA pipeline.

WHY THIS EXISTS
---------------
The C++ estimator in src/analyze_multistation_aoa.cpp turns an inter-channel phase
difference into an angle:

        theta = asin( dphi * lambda / (2*pi*d) )          # angle off array broadside

That angle is only meaningful once we know the array geometry (spacing d) and, for a
real compass bearing, the array orientation + receiver location. We are currently
BLOCKED on the physical array position — but we do NOT need it to validate the math,
the calibration, the phase-unwrapping, the fusion, or the whole C++ binary end to end.

This script lets us inject a KNOWN angle of arrival and check what comes back out.
It is the dependency-free "useful 20%" of MATLAB's Phased Array System Toolbox:
model a 2-element array, synthesize the wavefront, add noise, run estimators, and
measure error against ground truth.

TWO MODES
---------
1) --emit-iq   Write a synthetic interleaved 2-channel complex64 file in the EXACT
               format src/analyze_multistation_aoa.cpp reads, so you can run your REAL
               C++ binary against a signal whose true AoA you already know.

2) --sweep     Run a pure-numpy replica of the estimator over ranges of AoA and SNR and
               report error metrics (RMSE/bias) + demonstrate spatial aliasing when the
               spacing exceeds lambda/2. No C++ needed.

CONVENTIONS (mirrored from the C++ so results are directly comparable)
----------------------------------------------------------------------
* File layout: samples interleaved per-sample as complex64 (float32 re, float32 im):
      rx0[0], rx1[0], rx0[1], rx1[1], ...
  (C++ reads buffer[2*i] -> rx0, buffer[2*i+1] -> rx1.)
* rx1 leads rx0 by dphi = 2*pi*d*sin(theta)/lambda, i.e. rx1 = rx0 * exp(j*dphi).
* theta is measured from BROADSIDE (0 deg = wavefront perpendicular to the baseline).
* A "station" is a complex tone at RF = rf_center + offset (offset > 0).
"""

import argparse
import math
import sys
import numpy as np

C = 299_792_458.0            # speed of light, m/s (matches C++ analyze constant)
FFT_LEN = 8192               # must match FFT_LEN in analyze_multistation_aoa.cpp
DEFAULT_SR = 15_000_000.0    # capture sample rate from read_from_record.py


# ----------------------------------------------------------------------------- math
def aoa_to_dphi(theta_deg, d_m, lambda_m):
    """True inter-channel phase (radians) for a source at broadside angle theta."""
    return 2.0 * np.pi * d_m * np.sin(np.deg2rad(theta_deg)) / lambda_m


def wrap_to_pi(a):
    """Wrap angle(s) to (-pi, pi]. Mirrors wrap_to_pi() in the C++."""
    return (a + np.pi) % (2.0 * np.pi) - np.pi


def make_phase_physically_valid(dphi, lambda_m, d_m):
    """
    Replica of make_phase_physically_valid() in the C++: among dphi + 2*pi*k
    (k in -2..2) pick the candidate with smallest magnitude that stays within the
    physically reachable range |phase| <= 2*pi*d/lambda. Undoes 2*pi wrap ambiguity
    ONLY when d <= lambda/2; when d > lambda/2 the mapping is not unique (aliasing).
    """
    max_phase = 2.0 * np.pi * d_m / lambda_m
    best, best_abs = dphi, abs(dphi)
    for k in (-2, -1, 0, 1, 2):
        cand = dphi + 2.0 * np.pi * k
        if abs(cand) <= max_phase and abs(cand) < best_abs:
            best, best_abs = cand, abs(cand)
    return best


def estimate_aoa(dphi_meas, d_m, lambda_m):
    """dphi (radians, possibly wrapped/noisy) -> estimated theta in degrees, or NaN."""
    dphi_u = make_phase_physically_valid(dphi_meas, lambda_m, d_m)
    x = dphi_u * lambda_m / (2.0 * np.pi * d_m)
    if abs(x) > 1.0:
        return float("nan")
    return np.rad2deg(np.arcsin(x))


def snr_to_phase_std(snr_db, n_coherent):
    """
    Approx std of the phase-difference estimate (radians) at a given per-sample SNR
    after coherent averaging over n_coherent samples. For high SNR the phase error of
    one channel ~ 1/sqrt(2*SNR); the difference of two independent channels adds in
    quadrature; coherent averaging divides variance by n. This is a teaching-grade
    model, not a rigorous CRLB, but captures the right 1/sqrt(SNR*N) trend.
    """
    snr_lin = 10.0 ** (snr_db / 10.0)
    per_ch = 1.0 / np.sqrt(2.0 * snr_lin)
    return np.sqrt(2.0) * per_ch / np.sqrt(max(1, n_coherent))


# -------------------------------------------------------------- N-element array + MUSIC
# WHY MUSIC MATTERS FOR GPS-FREE NAVIGATION
# -----------------------------------------
# The end goal is a position fix with no GPS: measure the bearing to several FM
# transmitters whose locations are known (FCC metadata), then intersect those
# bearings. Two things decide how good that fix is: (a) how accurate each bearing
# is, and (b) how many usable transmitters you can separate. MUSIC (MUltiple SIgnal
# Classification) is a super-resolution direction-of-arrival estimator that helps
# with both -- but only when you have enough antennas. Key fact: an N-element array
# has an (N - #sources)-dimensional "noise subspace", so it can resolve at most
# N-1 sources. On a 2-element array MUSIC handles 1 source (marginal gain over the
# asin() phase method); the payoff grows as you add elements.
#
# HOW IT WORKS (the math you can explain in an interview)
#   1. Model each element's output as a sum of steered sources: x = A s + noise,
#      where column k of A is the steering vector a(theta_k) = exp(j 2*pi d m sin(theta)/lambda),
#      m = 0..N-1 is the element index.
#   2. Estimate the spatial covariance R = E[x x^H] ~= (1/T) sum_t x_t x_t^H.
#   3. Eigen-decompose R. The #sources largest eigenvalues span the SIGNAL subspace;
#      the rest span the NOISE subspace E_n. Steering vectors of true sources are
#      orthogonal to E_n, so the pseudo-spectrum P(theta) = 1 / (a^H E_n E_n^H a)
#      spikes at each true angle. Peaks of P are the DoA estimates.

def steering_vector(theta_deg, n_elements, d_m, lambda_m):
    """Uniform linear array steering vector for a source at broadside angle theta."""
    theta = np.deg2rad(theta_deg)
    m = np.arange(n_elements)
    return np.exp(1j * 2.0 * np.pi * d_m * m * np.sin(theta) / lambda_m)


def make_array_snapshots(source_angles, n_elements, d_m, lambda_m,
                         n_snapshots, snr_db, rng):
    """Synthesize T snapshots of an N-element array seeing the given source angles."""
    A = np.stack([steering_vector(a, n_elements, d_m, lambda_m)
                  for a in source_angles], axis=1)           # N x S
    n_src = A.shape[1]
    # Independent unit-power complex Gaussian source signals, S x T.
    s = (rng.standard_normal((n_src, n_snapshots))
         + 1j * rng.standard_normal((n_src, n_snapshots))) / np.sqrt(2.0)
    X = A @ s                                                 # N x T
    snr_lin = 10.0 ** (snr_db / 10.0)
    sigma = np.sqrt((1.0 / snr_lin) / 2.0)                    # per quadrature per element
    X += sigma * (rng.standard_normal(X.shape) + 1j * rng.standard_normal(X.shape))
    return X


def _spatial_covariance(X):
    return (X @ X.conj().T) / X.shape[1]


def music_spectrum(X, n_sources, n_elements, d_m, lambda_m, grid_deg):
    """Normalized MUSIC pseudo-spectrum over grid_deg."""
    R = _spatial_covariance(X)
    _, evecs = np.linalg.eigh(R)                     # eigenvalues ascending
    En = evecs[:, : n_elements - n_sources]          # noise subspace
    P = np.empty(grid_deg.size)
    for i, th in enumerate(grid_deg):
        a = steering_vector(th, n_elements, d_m, lambda_m)
        proj = En.conj().T @ a
        P[i] = 1.0 / max(np.vdot(proj, proj).real, 1e-12)
    return P / P.max()


def beamscan_spectrum(X, n_elements, d_m, lambda_m, grid_deg):
    """Conventional (Bartlett) beamformer spectrum -- the pre-MUSIC baseline."""
    R = _spatial_covariance(X)
    P = np.empty(grid_deg.size)
    for i, th in enumerate(grid_deg):
        a = steering_vector(th, n_elements, d_m, lambda_m)
        P[i] = np.vdot(a, R @ a).real
    return P / P.max()


def top_peaks(P, grid_deg, n):
    """Return the n strongest local maxima angles, sorted ascending."""
    idx = [i for i in range(1, len(P) - 1) if P[i] > P[i - 1] and P[i] > P[i + 1]]
    idx.sort(key=lambda i: P[i], reverse=True)
    return sorted(float(grid_deg[i]) for i in idx[:n])


def run_music(args):
    lam = C / args.rf_center
    d = args.spacing
    sources = [float(x) for x in args.sources.split(",")]
    n_src = len(sources)
    N = args.n_elements

    print("MUSIC demo: %d-element ULA  spacing=%.3f m  lambda=%.3f m (lambda/2=%.3f m)"
          % (N, d, lam, lam / 2.0))
    print("True source AoA(s): %s deg   snapshots=%d   SNR=%.0f dB\n"
          % (sources, args.snapshots, args.snr_db))
    if n_src > N - 1:
        print("  !! %d sources on a %d-element array: an N-element array resolves at most"
              " N-1 = %d sources. Expect MUSIC to fail/merge peaks -- this is the"
              " fundamental limit, and exactly why more antennas help navigation.\n"
              % (n_src, N, N - 1), file=sys.stderr)

    rng = np.random.default_rng(args.seed)
    grid = np.arange(-90.0, 90.0 + 1e-9, 0.1)
    X = make_array_snapshots(sources, N, d, lam, args.snapshots, args.snr_db, rng)

    Pm = music_spectrum(X, n_src, N, d, lam, grid)
    Pb = beamscan_spectrum(X, N, d, lam, grid)
    est_music = top_peaks(Pm, grid, n_src)
    est_beam = top_peaks(Pb, grid, n_src)

    def rmse(est):
        if len(est) != n_src:
            return float("nan")
        return float(np.sqrt(np.mean((np.array(sorted(est)) - np.array(sorted(sources))) ** 2)))

    print("%-22s %-28s %-10s" % ("method", "estimated AoA(s) [deg]", "RMSE[deg]"))
    print("%-22s %-28s %-10.3f" % ("MUSIC", str([round(e, 2) for e in est_music]), rmse(est_music)))
    print("%-22s %-28s %-10.3f" % ("beamscan (Bartlett)", str([round(e, 2) for e in est_beam]), rmse(est_beam)))

    # For the actual 2-element rig with a single source, compare to the asin() method
    # the C++ pipeline uses, so you can see MUSIC is ~equivalent there (no free lunch).
    if N == 2 and n_src == 1:
        R = _spatial_covariance(X)
        dphi = np.angle(R[1, 0])                      # inter-element phase from covariance
        est_phase = estimate_aoa(dphi, d, lam)
        print("%-22s %-28s %-10.3f"
              % ("asin() phase (C++)", str([round(est_phase, 2)]), abs(est_phase - sources[0])))

    if args.plot:
        try:
            import matplotlib.pyplot as plt
            plt.figure(figsize=(8, 4))
            plt.plot(grid, 10 * np.log10(Pm + 1e-12), label="MUSIC")
            plt.plot(grid, 10 * np.log10(Pb + 1e-12), "--", label="beamscan", alpha=0.7)
            for a in sources:
                plt.axvline(a, color="k", ls=":", alpha=0.5)
            plt.xlabel("AoA (deg from broadside)"); plt.ylabel("pseudo-spectrum (dB)")
            plt.title("MUSIC vs beamscan  (N=%d, SNR=%.0f dB)" % (N, args.snr_db))
            plt.legend(); plt.grid(True, alpha=0.3); plt.tight_layout()
            plt.savefig("music_spectrum.png", dpi=120)
            print("\nSaved music_spectrum.png")
        except ImportError:
            print("matplotlib not available; skipping --plot.", file=sys.stderr)


def run_aperture(args):
    """Synthetic-aperture (rail) study.

    Models ONE antenna stepping along a rail to N known positions, with a second antenna
    fixed as a phase reference. Because the scene is stationary and both channels share a
    stable reference (the rubidium-locked 10 MHz), the sequential measurements combine
    coherently into ONE synthetic array of N elements spaced by the rail step -- exactly
    like having N physical antennas at once. This is the 'panorama from one camera' idea.

    It shows the payoff we'd get from the rail before we have it: as the number of
    positions (the aperture) grows, the beam narrows, so direction finding sharpens and
    closely spaced transmitters that a 2-element array merges become resolvable.
    """
    lam = C / args.rf_center
    d = args.step if args.step else 0.5 * lam
    sources = [float(x) for x in args.sources.split(",")]
    n_src = len(sources)
    grid = np.arange(-90.0, 90.0 + 1e-9, 0.05)
    positions = [int(x) for x in args.positions.split(",")]

    print("Synthetic aperture: one antenna stepping by %.3f m per position, fixed reference."
          % d)
    print("rf=%.1f MHz  lambda=%.3f m (lambda/2=%.3f m)  true source(s)=%s deg  SNR=%.0f dB\n"
          % (args.rf_center / 1e6, lam, lam / 2, sources, args.snr_db))
    if d > lam / 2 + 1e-9:
        print("  !! rail step %.3f m > lambda/2 (%.3f m) -> grating lobes (spatial aliasing);"
              " keep the step <= lambda/2 or use non-uniform steps.\n" % (d, lam / 2))

    print("%-10s %-12s %-11s %-24s %-9s %s"
          % ("positions", "aperture(m)", "beamwidth", "MUSIC est(deg)", "RMSE", "resolved?"))
    for N in positions:
        rng = np.random.default_rng(args.seed)
        X = make_array_snapshots(sources, N, d, lam, args.snapshots, args.snr_db, rng)
        est = top_peaks(music_spectrum(X, n_src, N, d, lam, grid), grid, n_src)
        aperture = (N - 1) * d
        bw = math.degrees(0.89 * lam / aperture) if aperture > 0 else float("nan")
        if len(est) == n_src:
            rmse = math.sqrt(np.mean((np.array(sorted(est)) - np.array(sorted(sources))) ** 2))
            rstr, resolved = "%.2f" % rmse, "yes"
        else:
            rstr, resolved = "-", "NO (merged)"
        print("%-10d %-12.2f %-11s %-24s %-9s %s"
              % (N, aperture, "%.1f deg" % bw, str([round(e, 2) for e in est]), rstr, resolved))

    print("\nMore positions -> longer synthetic aperture -> narrower beam -> sharper bearings")
    print("and the ability to separate closer transmitters, all from ONE moving antenna.")
    print("Requires the stationary scene + coherent reference the rubidium clock provides.")

    if args.plot:
        try:
            import matplotlib.pyplot as plt
            plt.figure(figsize=(8, 4))
            for N in positions:
                rng = np.random.default_rng(args.seed)
                X = make_array_snapshots(sources, N, d, lam, args.snapshots, args.snr_db, rng)
                Pm = music_spectrum(X, n_src, N, d, lam, grid)
                plt.plot(grid, 10 * np.log10(Pm + 1e-12), label="%d positions" % N)
            for a in sources:
                plt.axvline(a, color="k", ls=":", alpha=0.4)
            plt.xlabel("AoA (deg)"); plt.ylabel("MUSIC pseudo-spectrum (dB)")
            plt.title("Synthetic aperture: beam sharpens with positions (step=%.2f m)" % d)
            plt.legend(); plt.grid(True, alpha=0.3)
            plt.xlim(min(sources) - 40, max(sources) + 40)
            plt.tight_layout(); plt.savefig("synthetic_aperture.png", dpi=120)
            print("\nSaved synthetic_aperture.png")
        except ImportError:
            print("matplotlib not available; skipping --plot.", file=sys.stderr)


# --------------------------------------------------------------------------- emit-iq
def parse_stations(spec):
    """'97.1:15,93.1:-30' -> [(97.1e6, 15.0), (93.1e6, -30.0)] as (RF Hz, AoA deg)."""
    out = []
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        mhz, aoa = chunk.split(":")
        out.append((float(mhz) * 1e6, float(aoa)))
    return out


def emit_iq(args):
    stations = parse_stations(args.stations)
    n_samples = args.windows * FFT_LEN
    n = np.arange(n_samples, dtype=np.float64)

    rng = np.random.default_rng(args.seed)
    rx0 = np.zeros(n_samples, dtype=np.complex128)
    rx1 = np.zeros(n_samples, dtype=np.complex128)

    cal_bias = np.deg2rad(args.cal_bias_deg)   # constant per-channel hardware phase

    print("Injecting stations (RF, true AoA, spacing = %.4f m):" % args.spacing)
    for rf_hz, aoa_deg in stations:
        offset = rf_hz - args.rf_center
        if not (0 < offset < args.sample_rate / 2):
            print("  !! %.1f MHz -> offset %.3f MHz is outside (0, fs/2); "
                  "it will NOT appear in the positive-frequency FFT half. Skipped."
                  % (rf_hz / 1e6, offset / 1e6), file=sys.stderr)
            continue
        lam = C / rf_hz
        dphi = aoa_to_dphi(aoa_deg, args.spacing, lam)
        tone = args.amp * np.exp(1j * 2.0 * np.pi * offset * n / args.sample_rate)
        rx0 += tone
        rx1 += tone * np.exp(1j * (dphi + cal_bias))
        max_unambig = np.rad2deg(np.arcsin(min(1.0, lam / (2 * args.spacing))))
        flag = "" if abs(aoa_deg) <= max_unambig else "  <-- AMBIGUOUS (|AoA| > unambig limit)"
        print("  %.1f MHz  AoA=%+6.1f deg  lambda=%.3f m  dphi_true=%+7.2f deg%s"
              % (rf_hz / 1e6, aoa_deg, lam, np.rad2deg(dphi), flag))

    if args.snr_db is not None:
        # noise power per channel set so that a single unit-amp tone sees the given SNR
        sig_p = args.amp ** 2
        noise_p = sig_p / (10.0 ** (args.snr_db / 10.0))
        sigma = np.sqrt(noise_p / 2.0)
        for rx in (rx0, rx1):
            rx += rng.normal(0, sigma, n_samples) + 1j * rng.normal(0, sigma, n_samples)
        print("Added AWGN at %.1f dB SNR (sigma=%.4f per quadrature)." % (args.snr_db, sigma))

    interleaved = np.empty(2 * n_samples, dtype=np.complex64)
    interleaved[0::2] = rx0.astype(np.complex64)
    interleaved[1::2] = rx1.astype(np.complex64)
    interleaved.tofile(args.out)

    print("\nWrote %s (%d samples/channel, %d windows, %.2f MB)."
          % (args.out, n_samples, args.windows,
             interleaved.nbytes / 1e6))
    print("\nRun your REAL C++ estimator against it and check theta_calibrated_deg:")
    print("  ./output/analyze_multistation_aoa %s %g %g %g %d %d"
          % (args.out, args.sample_rate, args.rf_center, args.spacing,
             args.windows, len(stations)))
    if args.cal_bias_deg != 0.0:
        print("\nNOTE: cal_bias=%.1f deg injected. PASS-1 calibration in the C++ estimates"
              " the bias from the STRONGEST station's average dphi and subtracts it —"
              " which silently assumes that station sits at broadside (AoA=0). If your"
              " strongest injected station is NOT at 0 deg, calibration will absorb its"
              " real angle as 'bias'. That is a genuine limitation worth demonstrating."
              % args.cal_bias_deg)


# ----------------------------------------------------------------------------- sweep
def run_sweep(args):
    lam = C / args.rf_center
    d = args.spacing
    max_unambig = lam / 2.0
    print("Sweep: rf_center=%.1f MHz  lambda=%.3f m  spacing=%.3f m  (lambda/2=%.3f m)"
          % (args.rf_center / 1e6, lam, d, max_unambig))
    print("Spacing is %s lambda/2 -> %s\n"
          % (("<=", "unambiguous") if d <= max_unambig else (">", "SPATIALLY ALIASED")))

    thetas = np.arange(-80, 80.001, 2.0)
    rng = np.random.default_rng(args.seed)

    print("%-8s %-12s %-12s %-10s" % ("SNR(dB)", "RMSE(deg)", "bias(deg)", "%unusable"))
    for snr_db in [40, 30, 20, 10, 5, 0]:
        sigma_phi = snr_to_phase_std(snr_db, args.n_coherent)
        errs, bad = [], 0
        for th in thetas:
            dphi_true = aoa_to_dphi(th, d, lam)
            for _ in range(args.trials):
                dphi_meas = wrap_to_pi(dphi_true + rng.normal(0, sigma_phi))
                est = estimate_aoa(dphi_meas, d, lam)
                if np.isnan(est):
                    bad += 1
                else:
                    errs.append(est - th)
        errs = np.array(errs)
        rmse = float(np.sqrt(np.mean(errs ** 2))) if errs.size else float("nan")
        bias = float(np.mean(errs)) if errs.size else float("nan")
        pct_bad = 100.0 * bad / (len(thetas) * args.trials)
        print("%-8d %-12.3f %-12.3f %-10.1f" % (snr_db, rmse, bias, pct_bad))

    if d > max_unambig:
        print("\nAliasing demo (noise-free): distinct true AoAs that map to the SAME")
        print("measured phase, so the estimator cannot tell them apart:")
        seen = {}
        for th in np.arange(-89, 89.001, 1.0):
            key = round(np.rad2deg(wrap_to_pi(aoa_to_dphi(th, d, lam))), 1)
            seen.setdefault(key, []).append(round(float(th), 1))
        collisions = [(k, v) for k, v in seen.items() if len(v) > 1]
        for k, v in sorted(collisions)[:8]:
            print("  measured dphi=%+7.1f deg  <-  true AoA in %s" % (k, v))
        if not collisions:
            print("  (none at this resolution)")

    if args.plot:
        _plot_transfer(d, lam)


def _plot_transfer(d, lam):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not available; skipping --plot.", file=sys.stderr)
        return
    thetas = np.arange(-89, 89.001, 0.5)
    dphi = np.rad2deg(wrap_to_pi(aoa_to_dphi(thetas, d, lam)))
    plt.figure(figsize=(7, 4))
    plt.plot(thetas, dphi)
    plt.xlabel("True AoA (deg from broadside)")
    plt.ylabel("Measured phase diff, wrapped (deg)")
    plt.title("AoA -> phase transfer  (d=%.3f m, lambda=%.3f m)" % (d, lam))
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig("aoa_transfer.png", dpi=120)
    print("Saved aoa_transfer.png")


# ------------------------------------------------------------------------------ cli
def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sample-rate", type=float, default=DEFAULT_SR)
    p.add_argument("--rf-center", type=float, default=98.0e6,
                   help="SDR tune frequency in Hz (default 98 MHz)")
    p.add_argument("--spacing", type=float, default=None,
                   help="antenna spacing in m (default lambda/2 at rf-center)")
    p.add_argument("--seed", type=int, default=42)

    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("emit-iq", help="write a synthetic 2-channel IQ test vector")
    e.add_argument("--stations", default="97.1:20,93.1:-35",
                   help="comma list of MHz:AoA_deg (default '97.1:20,93.1:-35')")
    e.add_argument("--windows", type=int, default=40, help="FFT windows to generate")
    e.add_argument("--amp", type=float, default=1.0)
    e.add_argument("--snr-db", type=float, default=None, help="add AWGN at this SNR")
    e.add_argument("--cal-bias-deg", type=float, default=0.0,
                   help="constant per-channel phase offset to inject on rx1")
    e.add_argument("--out", default="data/sim_aoa.iq")

    s = sub.add_parser("sweep", help="numpy error/aliasing analysis, no C++ needed")
    s.add_argument("--trials", type=int, default=200)
    s.add_argument("--n-coherent", type=int, default=1500,
                   help="coherently averaged samples (mirrors XSPEC_MIN_SAMPLES)")
    s.add_argument("--plot", action="store_true")

    m = sub.add_parser("music", help="MUSIC vs beamscan on an N-element array")
    m.add_argument("--n-elements", type=int, default=2,
                   help="array elements (default 2 = your real rig; try 4/8)")
    m.add_argument("--sources", default="20",
                   help="comma list of true source AoAs in deg (default '20')")
    m.add_argument("--snapshots", type=int, default=256, help="time snapshots for covariance")
    m.add_argument("--snr-db", type=float, default=20.0)
    m.add_argument("--plot", action="store_true")

    a = sub.add_parser("aperture", help="synthetic-aperture (rail) study: resolution vs positions")
    a.add_argument("--positions", default="2,3,4,8,16",
                   help="comma list of rail-position counts to sweep (default 2,3,4,8,16)")
    a.add_argument("--step", type=float, default=None,
                   help="rail step between positions in m (default lambda/2 at rf-center)")
    a.add_argument("--sources", default="16,24",
                   help="true source AoAs in deg (default '16,24' = two 8 deg apart)")
    a.add_argument("--snapshots", type=int, default=256)
    a.add_argument("--snr-db", type=float, default=20.0)
    a.add_argument("--plot", action="store_true")

    args = p.parse_args()
    if args.spacing is None:
        args.spacing = 0.5 * C / args.rf_center

    if args.cmd == "emit-iq":
        emit_iq(args)
    elif args.cmd == "sweep":
        run_sweep(args)
    elif args.cmd == "music":
        run_music(args)
    elif args.cmd == "aperture":
        run_aperture(args)


if __name__ == "__main__":
    main()
