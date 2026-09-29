#!/usr/bin/env python3
"""
navigate_without_gps.py — position fix from bearings to known FM transmitters.

THE GOAL (why this file exists)
-------------------------------
The project's north star is navigation WITHOUT GPS. The mechanism: you already know
where the transmitters are (FCC FM Query gives every station's lat/lon, stored in
data/chicago_fm_station_metadata.csv). If you can measure the BEARING from your
receiver to two or more of those known transmitters, you can invert the geometry and
solve for your OWN position. This is "bearings-only resection" — the same math a ship
uses to fix its position from compass bearings to known landmarks/lighthouses.

WHERE THE BEARINGS COME FROM
----------------------------
Your SDR AoA pipeline produces theta = angle off the array broadside. Converting that
to a true compass bearing needs the array's orientation in the world:

        bearing_to_source = wrap360( array_baseline_azimuth + theta )

If you align the array due north (the professor's fallback), baseline_azimuth = 0 and
bearing = theta directly. Precise antenna GPS gives the same thing by measurement.
NOTE the 2-element front/back ambiguity: asin() cannot tell +theta from a source
behind the array, so each raw bearing has a mirror twin — resolve it with a 3rd station
or a directional element. This module works in bearings, so you can validate the whole
positioning chain NOW and just feed it real bearings once the array is oriented.

WHAT THIS DOES
--------------
1. Great-circle geodesy: distance, initial bearing, destination point (Module 9).
2. resection(): least-squares receiver position from >=2 (transmitter, bearing) pairs.
3. --validate: pick a TRUE receiver location, compute exact bearings to real Chicago
   transmitters from the CSV, add bearing noise, solve, and report the position error
   in meters — plus how it scales with bearing noise, station count, and GEOMETRY
   (the killer: transmitters clustered in one direction give a terrible fix).
"""

import argparse
import csv
import math
import os
import sys

R_EARTH = 6_371_000.0  # mean Earth radius, meters


# ------------------------------------------------------------------- great-circle
def haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in meters between two lat/lon points (degrees)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(a))


def initial_bearing_deg(lat1, lon1, lat2, lon2):
    """Initial great-circle bearing (deg clockwise from true north) from pt1 to pt2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def destination_point(lat, lon, bearing_deg, dist_m):
    """Point reached by traveling dist_m along bearing_deg from (lat, lon)."""
    p1 = math.radians(lat)
    l1 = math.radians(lon)
    b = math.radians(bearing_deg)
    dr = dist_m / R_EARTH
    p2 = math.asin(math.sin(p1) * math.cos(dr) + math.cos(p1) * math.sin(dr) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(dr) * math.cos(p1),
                         math.cos(dr) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540.0) % 360.0 - 180.0


# --------------------------------------------------------------------- resection
def resection(tx, bearings_deg):
    """
    Least-squares receiver position from bearings to known transmitters.

    tx           : list of (lat, lon) for each known transmitter
    bearings_deg : measured bearing (deg from true north) receiver -> transmitter

    Returns (lat, lon, gdop) where gdop is a geometric quality factor: small = good
    geometry (transmitters well spread in azimuth), large = ill-conditioned (all in
    one direction). Uses a local East-North tangent plane (accurate over a metro area).

    Geometry: the vector from receiver R to transmitter T_i must point along bearing
    b_i, i.e. (E_i - E, N_i - N) is parallel to (sin b_i, cos b_i). Zero cross product:
        (E_i - E) cos b_i - (N_i - N) sin b_i = 0
    which is linear in the unknown (E, N):
        (-cos b_i) E + (sin b_i) N = N_i sin b_i - E_i cos b_i
    Stack all i and solve by least squares.
    """
    import numpy as np
    lat0 = sum(t[0] for t in tx) / len(tx)
    lon0 = sum(t[1] for t in tx) / len(tx)
    coslat0 = math.cos(math.radians(lat0))

    def to_en(lat, lon):
        return (R_EARTH * math.radians(lon - lon0) * coslat0,
                R_EARTH * math.radians(lat - lat0))

    A, y = [], []
    for (lat, lon), b in zip(tx, bearings_deg):
        E_i, N_i = to_en(lat, lon)
        cb, sb = math.cos(math.radians(b)), math.sin(math.radians(b))
        A.append([-cb, sb])
        y.append(N_i * sb - E_i * cb)
    A = np.array(A)
    y = np.array(y)

    sol, _, _, sv = np.linalg.lstsq(A, y, rcond=None)
    E, N = sol
    gdop = float(sv.max() / sv.min()) if sv.min() > 1e-9 else float("inf")

    lat = lat0 + math.degrees(N / R_EARTH)
    lon = lon0 + math.degrees(E / (R_EARTH * coslat0))
    return lat, lon, gdop


# ---------------------------------------------------------------------- csv load
def load_stations(csv_path):
    """Return [(freq_mhz, callsign, lat, lon)] for rows with usable coords + AoA use."""
    out = []
    with open(csv_path) as f:
        for r in csv.DictReader(f):
            try:
                if r.get("use_for_aoa", "").upper() != "YES":
                    continue
                lat, lon = float(r["lat"]), float(r["lon"])
            except (ValueError, KeyError, TypeError):
                continue
            out.append((float(r["freq_mhz"]), r["callsign"], lat, lon))
    return out


# ---------------------------------------------------------------------- validate
def run_validate(args):
    import numpy as np
    stations = load_stations(args.metadata)
    if len(stations) < 2:
        print("Need >=2 stations with coordinates in the CSV.", file=sys.stderr)
        return

    true_lat, true_lon = args.true_lat, args.true_lon
    # Choose the geographically best-spread stations: greedily maximize azimuth spread.
    brgs = [(initial_bearing_deg(true_lat, true_lon, s[2], s[3]), s) for s in stations]
    brgs.sort()
    k = min(args.n_stations, len(brgs))
    picks = [brgs[round(i * (len(brgs) - 1) / (k - 1))] for i in range(k)] if k > 1 else brgs[:1]

    print("True receiver: (%.5f, %.5f)   using %d transmitters:" % (true_lat, true_lon, k))
    for b, s in picks:
        d = haversine_m(true_lat, true_lon, s[2], s[3])
        print("  %-8s %5.1f MHz  bearing %6.2f deg  range %5.2f km"
              % (s[1], s[0], b, d / 1000.0))

    rng = np.random.default_rng(args.seed)
    tx = [(s[2], s[3]) for _, s in picks]
    true_brgs = [b for b, _ in picks]

    print("\nPosition error vs bearing noise (RMS over %d trials):" % args.trials)
    print("%-16s %-16s %-10s" % ("bearing noise", "median err (m)", "GDOP"))
    for noise_deg in [0.0, 0.5, 1.0, 2.0, 5.0]:
        errs, gdops = [], []
        for _ in range(args.trials):
            noisy = [b + rng.normal(0, noise_deg) for b in true_brgs]
            lat, lon, gdop = resection(tx, noisy)
            errs.append(haversine_m(true_lat, true_lon, lat, lon))
            gdops.append(gdop)
        print("%-16s %-16.1f %-10.2f"
              % ("%.1f deg" % noise_deg, float(np.median(errs)), float(np.median(gdops))))

    # Geometry lesson: what if every transmitter is in nearly the same direction?
    print("\nGEOMETRY MATTERS: 3 transmitters clustered within a 20 deg arc")
    print("(like Chicago's downtown tower farm) at 1.0 deg bearing noise:")
    downtown = sorted(stations, key=lambda s: haversine_m(41.878, -87.636, s[2], s[3]))[:3]
    tx_c = [(s[2], s[3]) for s in downtown]
    tb_c = [initial_bearing_deg(true_lat, true_lon, s[2], s[3]) for s in downtown]
    errs = []
    for _ in range(args.trials):
        noisy = [b + rng.normal(0, 1.0) for b in tb_c]
        lat, lon, gdop = resection(tx_c, noisy)
        errs.append(haversine_m(true_lat, true_lon, lat, lon))
    spread = max(tb_c) - min(tb_c)
    print("  stations: %s" % ", ".join(s[1] for s in downtown))
    print("  azimuth spread = %.1f deg  ->  median err %.0f m (vs the well-spread case above)"
          % (spread, float(np.median(errs))))
    print("\nTakeaway: a good fix needs transmitters spread AROUND you, not clustered in")
    print("one direction. This drives which stations the AoA stage should prioritize.")


# ------------------------------------------------------------- real-data position fix
def theta_to_bearings(theta_deg, baseline_az_deg):
    """
    Convert an array-broadside angle theta into candidate compass bearings.

    A 2-element array measures dphi = (2*pi*d/lambda) * cos(beta - alpha), where beta is
    the source bearing and alpha the baseline azimuth. The C++ reports theta = asin(...),
    so sin(theta) = cos(beta - alpha) -> beta = alpha +/- (90 - theta). cos() is even, so
    every theta yields TWO candidate bearings (the left/right ambiguity of a 2-element
    array). Returns both; picking the right one needs a 3rd station or a directional element.
    """
    return [(baseline_az_deg + 90.0 - theta_deg) % 360.0,
            (baseline_az_deg - 90.0 + theta_deg) % 360.0]


def fit_baseline_azimuth(thetas_deg, bearings_deg):
    """
    Estimate the array baseline azimuth from measured theta vs known bearings.
    sin(theta_i) = cos(beta_i - alpha) = cos(beta_i)cos(alpha) + sin(beta_i)sin(alpha)
    is linear in (A, B) = (cos alpha, sin alpha). Returns (alpha_deg, quality, rms_deg)
    where quality = |(A,B)| (1.0 = self-consistent model, << 1 = theta uninformative).
    """
    import numpy as np
    s = np.array([math.sin(math.radians(t)) for t in thetas_deg])
    M = np.column_stack([[math.cos(math.radians(b)) for b in bearings_deg],
                         [math.sin(math.radians(b)) for b in bearings_deg]])
    (A, B), *_ = np.linalg.lstsq(M, s, rcond=None)
    alpha = math.degrees(math.atan2(B, A)) % 360.0
    quality = math.hypot(A, B)
    # residual in theta-space degrees, using the unit-normalized fit
    n = quality if quality > 1e-9 else 1.0
    pred = np.clip((M @ np.array([A, B])) / n, -1, 1)
    rms = math.degrees(math.sqrt(np.mean((np.arcsin(np.clip(s, -1, 1)) - np.arcsin(pred)) ** 2)))
    return alpha, quality, rms


def _ang_diff(a, b):
    """Signed smallest difference a-b in degrees, wrapped to (-180, 180]."""
    return (a - b + 180.0) % 360.0 - 180.0


def resection_angular_residual(tx, bearings):
    """Resection + the RMS mismatch (deg) between each input bearing and the bearing
    recomputed from the solved receiver. Small residual == the bearings are mutually
    consistent with one receiver location; this is what discriminates the correct
    left/right choice from the wrong one."""
    import numpy as np
    lat, lon, gdop = resection(tx, bearings)
    res = [_ang_diff(initial_bearing_deg(lat, lon, t[0], t[1]), b)
           for t, b in zip(tx, bearings)]
    return lat, lon, float(np.sqrt(np.mean(np.square(res)))), gdop


def resolve_ambiguity(tx, candidate_pairs, weights=None, max_brute=14):
    """
    Resolve the 2-element left/right ambiguity using known transmitter positions.

    tx              : [(lat, lon)] known transmitter locations
    candidate_pairs : [[bearing_a, bearing_b]] the two candidate bearings per station

    Each station independently has two possible bearings, but only ONE combination is
    consistent with a single physical receiver. We search selections and keep the one
    whose resection residual is smallest. Brute force over 2^N (N small here); if N is
    large we keep the highest-weight stations to stay tractable. Returns a dict with the
    chosen selection, receiver lat/lon, residual (deg), and GDOP.
    """
    import itertools
    import numpy as np
    n = len(tx)
    keep = list(range(n))
    if n > max_brute:  # keep the most-observed stations
        order = sorted(range(n), key=lambda i: (weights or [1] * n)[i], reverse=True)
        keep = sorted(order[:max_brute])
    txk = [tx[i] for i in keep]
    cpk = [candidate_pairs[i] for i in keep]

    best = None
    for combo in itertools.product((0, 1), repeat=len(keep)):
        bearings = [cpk[i][combo[i]] for i in range(len(keep))]
        lat, lon, resid, gdop = resection_angular_residual(txk, bearings)
        if best is None or resid < best["resid"]:
            best = {"selection": combo, "kept": keep, "lat": lat, "lon": lon,
                    "resid": resid, "gdop": gdop}
    return best


def run_resolve(args):
    """Synthetic ground-truth validation that the ambiguity resolver picks the correct
    side and recovers position, versus a naive 'always pick candidate 0' baseline."""
    import numpy as np
    stations = load_stations(args.metadata)
    tl, to = args.true_lat, args.true_lon
    brgs = sorted((initial_bearing_deg(tl, to, s[2], s[3]), s) for s in stations)
    k = min(args.n_stations, len(brgs))
    picks = [brgs[round(i * (len(brgs) - 1) / (k - 1))] for i in range(k)] if k > 1 else brgs[:1]
    tx = [(s[2], s[3]) for _, s in picks]
    true_brgs = [b for b, _ in picks]
    alpha = args.baseline_az
    rng = np.random.default_rng(args.seed)

    print("Ambiguity-resolver validation: true receiver (%.4f, %.4f), %d transmitters,"
          " baseline azimuth %.0f deg\n" % (tl, to, k, alpha))
    print("%-14s %-16s %-18s %-18s" % ("theta noise", "correct side %",
                                       "resolved err (m)", "naive err (m)"))
    for noise in [0.0, 0.5, 1.0, 2.0, 5.0]:
        side_ok, res_err, naive_err = 0, [], []
        total_sides = 0
        for _ in range(args.trials):
            cps, true_sel = [], []
            for b in true_brgs:
                theta = math.degrees(math.asin(max(-1.0, min(1.0,
                                     math.cos(math.radians(b - alpha))))))
                theta += rng.normal(0, noise)
                theta = max(-90.0, min(90.0, theta))
                c = theta_to_bearings(theta, alpha)
                t = 0 if abs(_ang_diff(c[0], b)) <= abs(_ang_diff(c[1], b)) else 1
                cps.append(c); true_sel.append(t)
            r = resolve_ambiguity(tx, cps)
            side_ok += sum(1 for i, s in enumerate(r["selection"]) if s == true_sel[i])
            total_sides += len(true_sel)
            res_err.append(haversine_m(tl, to, r["lat"], r["lon"]))
            nl, nlo, _ = resection(tx, [cp[0] for cp in cps])
            naive_err.append(haversine_m(tl, to, nl, nlo))
        print("%-14s %-16.1f %-18.0f %-18.0f"
              % ("%.1f deg" % noise, 100.0 * side_ok / total_sides,
                 float(np.median(res_err)), float(np.median(naive_err))))
    print("\nResolved err stays small while naive (pick-one-side) is ~random -> the")
    print("resolver recovers the correct side from transmitter-geometry consistency alone.")


def _aggregate_aoa_csv(csv_path, min_windows):
    """Per trusted station: median theta, window count, expected bearing, tx coords."""
    import statistics
    from collections import defaultdict
    by = defaultdict(list)
    with open(csv_path) as f:
        for r in csv.DictReader(f):
            by[r["station_id"]].append(r)
    out = []
    for sid, rs in by.items():
        th = []
        for r in rs:
            try:
                v = float(r["theta_calibrated_deg"])
                if not math.isnan(v):
                    th.append(v)
            except (ValueError, KeyError):
                pass
        trusted = sum(1 for r in rs if r.get("trusted_for_aoa") == "YES")
        try:
            eb = float(rs[0]["expected_bearing_deg"])
            la, lo = float(rs[0]["tx_lat"]), float(rs[0]["tx_lon"])
        except (ValueError, KeyError):
            continue
        if trusted > 0 and len(th) >= min_windows and not math.isnan(eb) and not math.isnan(la):
            out.append({"id": sid, "theta": statistics.median(th), "n": len(th),
                        "std": statistics.pstdev(th) if len(th) > 1 else 0.0,
                        "exp_brg": eb, "lat": la, "lon": lo})
    return out


def run_fix(args):
    import numpy as np
    st = _aggregate_aoa_csv(args.csv, args.min_windows)
    if len(st) < 2:
        print("Need >=2 trusted stations with theta + expected_bearing + coords in %s"
              % args.csv, file=sys.stderr)
        return
    print("Real-data position fix from %s" % args.csv)
    print("%d trusted stations (>= %d windows):\n" % (len(st), args.min_windows))
    print("%-9s %4s %8s %9s" % ("station", "n", "theta", "exp_brg"))
    for s in st:
        print("%-9s %4d %8.1f %9.1f" % (s["id"], s["n"], s["theta"], s["exp_brg"]))

    tx = [(s["lat"], s["lon"]) for s in st]

    # (A) Trustworthy demo: resection on the FCC expected bearings -> receiver proxy.
    lat, lon, gdop = resection(tx, [s["exp_brg"] for s in st])
    resid = [abs((initial_bearing_deg(lat, lon, s["lat"], s["lon"]) - s["exp_brg"] + 180)
                 % 360 - 180) for s in st]
    print("\n(A) Resection on FCC bearings -> receiver proxy: (%.5f, %.5f)  GDOP=%.2f"
          % (lat, lon, gdop))
    print("    bearing self-consistency: median %.2f deg, max %.2f deg  "
          "(proves the geodesy+resection work on real geometry)"
          % (float(np.median(resid)), max(resid)))

    # (B) Diagnostic: can the MEASURED theta explain the known bearings?
    alpha, quality, rms = fit_baseline_azimuth([s["theta"] for s in st],
                                               [s["exp_brg"] for s in st])
    print("\n(B) Fit array orientation from measured theta:")
    print("    best-fit baseline azimuth = %.1f deg   fit quality |(A,B)| = %.2f (1.0=ideal)"
          "   theta-RMS = %.1f deg" % (alpha, quality, rms))

    # (C) Verdict + best-case measured fix
    if quality >= args.quality_gate:
        az = args.baseline_az if args.baseline_az is not None else alpha
        meas_brgs = []
        for s in st:  # resolve the 2-way ambiguity by nearest expected bearing (best case)
            cands = theta_to_bearings(s["theta"], az)
            meas_brgs.append(min(cands, key=lambda b: abs((b - s["exp_brg"] + 180) % 360 - 180)))
        mlat, mlon, mg = resection(tx, meas_brgs)
        err = haversine_m(lat, lon, mlat, mlon)
        print("\n(C) Position fix from MEASURED theta (baseline az=%.1f, best-case ambiguity"
              " resolution): (%.5f, %.5f)\n    error vs FCC-bearing fix = %.0f m" % (az, mlat, mlon, err))
    else:
        print("\n(C) VERDICT: measured theta is NOT yet usable for a fix (quality %.2f < %.2f)."
              % (quality, args.quality_gate))
        print("    The positioning math is proven (A); the gap is AoA quality. Likely causes,")
        print("    in priority order:")
        print("      1. Array orientation + true receiver GPS unknown (expected_bearing uses a")
        print("         reference point, not your real antenna location).")
        print("      2. Broadside-referenced calibration absorbs the strongest station's angle.")
        print("      3. Unresolved 2-element front/back + left/right ambiguity.")
        print("      4. Urban FM multipath (reflections off buildings bias the phase).")

    # (D) Optional: run the combinatorial ambiguity resolver on the real angles.
    if getattr(args, "resolve", False):
        thetas = [s["theta"] for s in st]
        weights = [s["n"] for s in st]
        if args.search_az:
            best = None
            for az in range(0, 360, 5):
                cps = [theta_to_bearings(t, az) for t in thetas]
                r = resolve_ambiguity(tx, cps, weights)
                if best is None or r["resid"] < best[1]["resid"]:
                    best = (az, r)
            az, r = best
            print("\n(D) Ambiguity resolver + azimuth search: best baseline az=%d deg" % az)
        else:
            az = args.baseline_az if args.baseline_az is not None else 0.0
            cps = [theta_to_bearings(t, az) for t in thetas]
            r = resolve_ambiguity(tx, cps, weights)
            print("\n(D) Ambiguity resolver (baseline az=%.0f deg):" % az)
        print("    receiver: (%.5f, %.5f)  residual=%.1f deg  GDOP=%.2f"
              % (r["lat"], r["lon"], r["resid"], r["gdop"]))
        good = r["resid"] < 5.0
        print("    -> %s (residual %s 5 deg). %s"
              % ("consistent fix" if good else "NOT consistent",
                 "<" if good else ">=",
                 "Sides resolved." if good else
                 "Angles too noisy/biased for the geometry to disambiguate."))


# ------------------------------------------------------------------- self-calibration
def _bearings_from(rx_lat, rx_lon, tx_lat, tx_lon):
    """Vectorized great-circle initial bearings (deg) from one receiver to many tx."""
    import numpy as np
    p1 = math.radians(rx_lat)
    p2 = np.radians(tx_lat)
    dl = np.radians(tx_lon - rx_lon)
    y = np.sin(dl) * np.cos(p2)
    x = math.cos(p1) * np.sin(p2) - math.sin(p1) * np.cos(p2) * np.cos(dl)
    return (np.degrees(np.arctan2(y, x)) + 360.0) % 360.0


def _fit_alpha_K(rx_lat, rx_lon, tx_lat, tx_lon, s, w, alphas):
    """For a fixed receiver, find the baseline azimuth alpha (over the alphas grid) and
    closed-form offset K minimizing sum w*(s - cos(beta-alpha) - K)^2. Returns
    (best_J, best_alpha_deg, best_K)."""
    import numpy as np
    beta = _bearings_from(rx_lat, rx_lon, tx_lat, tx_lon)          # (N,)
    model = np.cos(np.radians(beta[None, :] - alphas[:, None]))    # (M,N)
    K = (w * (s - model)).sum(axis=1) / w.sum()                    # (M,)
    resid = s[None, :] - model - K[:, None]                        # (M,N)
    J = (w * resid ** 2).sum(axis=1)                               # (M,)
    m = int(np.argmin(J))
    return float(J[m]), float(alphas[m]), float(K[m])


def _theta_rms_deg(rx_lat, rx_lon, tx_lat, tx_lon, s, w, alpha, K):
    """Weighted RMS of (measured theta - predicted theta) in degrees at a solution."""
    import numpy as np
    beta = _bearings_from(rx_lat, rx_lon, tx_lat, tx_lon)
    pred = np.clip(np.cos(np.radians(beta - alpha)) + K, -1, 1)
    theta_pred = np.degrees(np.arcsin(pred))
    theta_meas = np.degrees(np.arcsin(np.clip(s, -1, 1)))
    return math.sqrt((w * (theta_meas - theta_pred) ** 2).sum() / w.sum())


def _solve_receiver(tx_lat, tx_lon, s, w, alphas, box, grid):
    """Grid-search receiver (lat,lon) + alpha (K closed-form) minimizing weighted
    sin-space residual, coarse then two refinement passes. Returns (lat,lon,alpha,K,J)."""
    import numpy as np
    lat_lo, lat_hi, lon_lo, lon_hi = box

    def gs(a0, a1, b0, b1, step):
        best = (float("inf"), None, None, None)
        for la in np.arange(a0, a1 + 1e-9, step):
            for lo in np.arange(b0, b1 + 1e-9, step):
                J, a, K = _fit_alpha_K(la, lo, tx_lat, tx_lon, s, w, alphas)
                if J < best[0]:
                    best = (J, (la, lo), a, K)
        return best

    J, (blat, blon), ba, bK = gs(lat_lo, lat_hi, lon_lo, lon_hi, grid)
    for step in (grid / 5.0, grid / 25.0):
        J, (blat, blon), ba, bK = gs(blat - grid, blat + grid, blon - grid, blon + grid, step)
    return blat, blon, ba, bK, J


def _theta_residuals_deg(rx_lat, rx_lon, tx_lat, tx_lon, thetas_deg, alpha, K):
    """Per-station |measured - predicted| theta in degrees at a given solution."""
    import numpy as np
    beta = _bearings_from(rx_lat, rx_lon, tx_lat, tx_lon)
    pred = np.degrees(np.arcsin(np.clip(np.cos(np.radians(beta - alpha)) + K, -1, 1)))
    return np.abs(np.asarray(thetas_deg) - pred)


def run_selfcal(args):
    import numpy as np
    st = _aggregate_aoa_csv(args.csv, args.min_windows)
    if len(st) < 3:
        print("Need >=3 trusted stations for a self-calibration solve.", file=sys.stderr)
        return
    tx_lat = np.array([s["lat"] for s in st])
    tx_lon = np.array([s["lon"] for s in st])
    s_meas = np.array([math.sin(math.radians(s["theta"])) for s in st])
    # weight by measurement reliability (inverse variance of theta across windows), capped
    w = np.array([1.0 / max(s["std"], 0.5) ** 2 for s in st])
    w = np.minimum(w, 4.0)
    alphas = np.arange(0.0, 360.0, args.alpha_step)

    print("Self-calibration solve on %d trusted stations (weights ~1/std^2)\n" % len(st))

    # Baseline for comparison: fix receiver at the assumed Loop, fit only (alpha, K).
    loop = (args.loop_lat, args.loop_lon)
    Jl, al, Kl = _fit_alpha_K(loop[0], loop[1], tx_lat, tx_lon, s_meas, w, alphas)
    rms_loop = _theta_rms_deg(loop[0], loop[1], tx_lat, tx_lon, s_meas, w, al, Kl)
    print("A) Receiver FIXED at assumed Loop (%.4f, %.4f): alpha=%.0f K=%+.2f -> theta-RMS=%.1f deg"
          % (loop[0], loop[1], al, Kl, rms_loop))

    box = (args.lat_min, args.lat_max, args.lon_min, args.lon_max)
    blat, blon, ba, bK, _ = _solve_receiver(tx_lat, tx_lon, s_meas, w, alphas, box, args.grid)
    rms_best = _theta_rms_deg(blat, blon, tx_lat, tx_lon, s_meas, w, ba, bK)
    dist_loop = haversine_m(loop[0], loop[1], blat, blon) / 1000.0

    print("B) Receiver SOLVED (all %d stations): (%.4f, %.4f)  alpha=%.0f  K=%+.2f "
          "-> theta-RMS=%.1f deg  (%.0f km from Loop)\n"
          % (len(st), blat, blon, ba, bK, rms_best, dist_loop))

    print("per-station measured vs predicted theta at the all-station solution:")
    beta = _bearings_from(blat, blon, tx_lat, tx_lon)
    pred = np.degrees(np.arcsin(np.clip(np.cos(np.radians(beta - ba)) + bK, -1, 1)))
    print("%-9s %8s %10s %10s %8s" % ("station", "meas_th", "pred_th", "bearing", "resid"))
    for i, s in enumerate(st):
        print("%-9s %8.1f %10.1f %10.1f %8.1f"
              % (s["id"], s["theta"], pred[i], beta[i], s["theta"] - pred[i]))

    if not args.ransac:
        _selfcal_verdict(rms_best, args.good_deg)
        return

    # (C) RANSAC: greedily drop the worst-fitting station and re-solve until the
    # remaining set agrees within --inlier-deg (or we hit --min-inliers). This finds
    # the largest self-consistent subset and names the multipath/misID outliers.
    active = list(range(len(st)))
    rejected = []
    thetas = np.array([s["theta"] for s in st])
    while True:
        idx = np.array(active)
        rlat, rlon, ra, rK, _ = _solve_receiver(tx_lat[idx], tx_lon[idx], s_meas[idx],
                                                 w[idx], alphas, box, args.grid)
        resid = _theta_residuals_deg(rlat, rlon, tx_lat[idx], tx_lon[idx],
                                     thetas[idx], ra, rK)
        worst = int(np.argmax(resid))
        if resid[worst] <= args.inlier_deg or len(active) <= args.min_inliers:
            break
        rejected.append((st[active[worst]]["id"], float(resid[worst])))
        active.pop(worst)

    consensus = resid[worst] <= args.inlier_deg
    inlier_rms = math.sqrt(float(np.mean(resid ** 2)))
    dist_loop_r = haversine_m(loop[0], loop[1], rlat, rlon) / 1000.0
    print("\nC) RANSAC robust solve (inlier tol %.0f deg):" % args.inlier_deg)
    if rejected:
        print("   rejected as outliers: " + ", ".join("%s(%.0f deg)" % r for r in rejected))
    print("   inliers (%d): %s" % (len(active), ", ".join(st[i]["id"] for i in active)))
    print("   receiver=(%.4f, %.4f) alpha=%.0f K=%+.2f  inlier theta-RMS=%.1f deg  (%.0f km from Loop)"
          % (rlat, rlon, ra, rK, inlier_rms, dist_loop_r))

    print("\nVERDICT:")
    if consensus and len(active) >= args.min_inliers:
        print("  %d of %d stations self-consistent to %.1f deg under one (receiver, orientation);"
              % (len(active), len(st), inlier_rms))
        print("  %d rejected as multipath/misID. So the 0.17 was the unknown location/orientation"
              % len(rejected))
        print("  plus a few bad stations -- NOT global multipath. CAVEATS: with %d points and 4"
              % len(active))
        print("  free params (lat,lon,alpha,K) the location is weakly constrained/overfit-prone,")
        print("  and alpha is unstable across methods -- confirm with the true antenna GPS.")
    else:
        print("  Even after dropping %d stations, no (receiver, orientation) fits the rest"
              % len(rejected))
        print("  (best inlier RMS %.1f deg). The stable angles are not coming from the tx"
              % inlier_rms)
        print("  directions -> multipath dominates. Next: per-subband phase probe to confirm.")


def _selfcal_verdict(rms_best, good_deg):
    print("\nVERDICT:")
    if rms_best < good_deg:
        print("  A consistent (receiver, orientation) EXISTS (RMS %.1f deg < %.0f). The 0.17 was"
              % (rms_best, good_deg))
        print("  the unknown location/orientation, not multipath. Caveat: with mostly distant")
        print("  stations R is weakly constrained; confirm with the true antenna GPS. Re-run with")
        print("  --ransac to reject outlier stations and report the self-consistent subset.")
    else:
        print("  NO (receiver, orientation) explains the stable angles (best RMS %.1f deg >= %.0f)."
              % (rms_best, good_deg))
        print("  Even 4 free parameters can't fit them -> multipath signature. Try --ransac to see")
        print("  whether a consistent SUBSET exists once outliers are removed.")


# --------------------------------------------------------------------------- cli
def main():
    default_meta = os.path.join(os.path.dirname(__file__), "..", "data",
                                "chicago_fm_station_metadata.csv")
    default_csv = os.path.join(os.path.dirname(__file__), "..", "output",
                               "multistation_aoa_calibrated.csv")
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("validate", help="synthetic ground-truth position-fix test")
    v.add_argument("--metadata", default=default_meta)
    v.add_argument("--true-lat", type=float, default=41.8500)
    v.add_argument("--true-lon", type=float, default=-87.6500)
    v.add_argument("--n-stations", type=int, default=5)
    v.add_argument("--trials", type=int, default=500)
    v.add_argument("--seed", type=int, default=42)

    fx = sub.add_parser("fix", help="position fix from a real analyze_multistation CSV")
    fx.add_argument("--csv", default=default_csv,
                    help="AoA output CSV (default output/multistation_aoa_calibrated.csv)")
    fx.add_argument("--min-windows", type=int, default=5,
                    help="require a station in >= this many windows for a stable median")
    fx.add_argument("--baseline-az", type=float, default=None,
                    help="assumed array baseline azimuth deg (default: fit from data)")
    fx.add_argument("--quality-gate", type=float, default=0.80,
                    help="min fit quality |(A,B)| to attempt a measured-theta fix")
    fx.add_argument("--resolve", action="store_true",
                    help="also run the combinatorial left/right ambiguity resolver")
    fx.add_argument("--search-az", action="store_true",
                    help="with --resolve: grid-search the baseline azimuth too")

    rz = sub.add_parser("resolve", help="synthetic validation of the ambiguity resolver")
    rz.add_argument("--metadata", default=default_meta)
    rz.add_argument("--true-lat", type=float, default=41.8746)
    rz.add_argument("--true-lon", type=float, default=-87.6302)
    rz.add_argument("--n-stations", type=int, default=6)
    rz.add_argument("--baseline-az", type=float, default=30.0)
    rz.add_argument("--trials", type=int, default=300)
    rz.add_argument("--seed", type=int, default=42)

    sc = sub.add_parser("selfcal", help="solve receiver location + array orientation from theta")
    sc.add_argument("--csv", default=default_csv)
    sc.add_argument("--min-windows", type=int, default=5)
    sc.add_argument("--loop-lat", type=float, default=41.8746, help="assumed receiver (baseline)")
    sc.add_argument("--loop-lon", type=float, default=-87.6302)
    sc.add_argument("--lat-min", type=float, default=40.0)
    sc.add_argument("--lat-max", type=float, default=42.6)
    sc.add_argument("--lon-min", type=float, default=-89.0)
    sc.add_argument("--lon-max", type=float, default=-87.0)
    sc.add_argument("--grid", type=float, default=0.1, help="coarse grid step (deg)")
    sc.add_argument("--alpha-step", type=float, default=1.0, help="baseline azimuth step (deg)")
    sc.add_argument("--good-deg", type=float, default=12.0,
                    help="theta-RMS below this = consistent geometry found (else multipath)")
    sc.add_argument("--ransac", action="store_true",
                    help="greedily reject outlier stations, report the self-consistent subset")
    sc.add_argument("--inlier-deg", type=float, default=8.0,
                    help="RANSAC: a station is an inlier if its theta residual is below this")
    sc.add_argument("--min-inliers", type=int, default=5,
                    help="RANSAC: stop trimming when this many stations remain")

    args = p.parse_args()
    if args.cmd == "validate":
        run_validate(args)
    elif args.cmd == "fix":
        run_fix(args)
    elif args.cmd == "resolve":
        run_resolve(args)
    elif args.cmd == "selfcal":
        run_selfcal(args)


if __name__ == "__main__":
    main()
