#!/usr/bin/env python3
"""
Minimum acceptance tests for the SDR AoA toolkit (numpy-only; no hardware, no captures).

Codifies the phase/AoA conventions and the honesty guards the research brief requires:
  1. synthetic plane wave -> estimator recovers the injected angle across freq/SNR/spacing,
     and an out-of-range phase correctly yields NaN (not a fabricated angle);
  2. swapping the two channels reverses the phase sign (documented convention);
  3. wrapped phase near +/-pi must be combined with a circular/phasor mean, not a naive mean;
  4. pure independent noise gives ~zero inter-antenna coherence (no spurious confident bearing);
  5. bearings-only resection recovers a receiver under good geometry but is degenerate
     (huge GDOP) for identical/parallel bearings -- one geometry cannot localize.

Run directly (`python tests/test_acceptance.py`) or under pytest.
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import simulate_aoa as S
import navigate_without_gps as NAV
from hd_vs_analog import msc

C = 299_792_458.0


def test_plane_wave_convention_recovers_angle():
    """A known injected AoA must be recovered, for d < lambda/2, across freq and spacing."""
    for f_hz in (88.1e6, 95.5e6, 107.9e6):
        lam = C / f_hz
        for d in (0.3 * lam, 0.5 * lam, 0.8318):
            if d > 0.5 * lam:
                continue  # skip aliased spacings for this unambiguous recovery test
            for theta in (-60, -25, 0, 17, 45):
                dphi = S.aoa_to_dphi(theta, d, lam)
                est = S.estimate_aoa(dphi, d, lam)
                assert abs(est - theta) < 1e-6, f"f={f_hz} d={d} theta={theta} -> {est}"


def test_out_of_range_phase_is_nan_not_fabricated():
    """A phase magnitude beyond what the geometry allows must reject (NaN), not invent."""
    lam = C / 95.5e6
    d = 0.8318  # d < lambda/2 so max_phase < pi; dphi=pi is physically impossible here
    assert math.isnan(S.estimate_aoa(math.pi, d, lam))


def test_channel_swap_reverses_sign():
    """dphi = arg(rx1 conj rx0); swapping channels conjugates it -> theta flips sign."""
    lam = C / 97.1e6
    d = 0.4 * lam
    for theta in (-50, -10, 15, 42):
        dphi = S.aoa_to_dphi(theta, d, lam)
        assert abs(S.estimate_aoa(-dphi, d, lam) + S.estimate_aoa(dphi, d, lam)) < 1e-6


def test_wrapped_phase_needs_circular_mean():
    """Angles straddling +/-pi: the phasor (circular) mean is correct; the naive mean is not."""
    ang = np.radians([179.0, -179.0, 178.0, -178.0])  # true central angle ~ 180 deg
    naive = np.mean(ang)                               # ~0 rad -- WRONG
    circular = np.angle(np.mean(np.exp(1j * ang)))     # ~ +/-pi -- RIGHT
    assert abs(naive) < 0.2                            # the naive mean is misleadingly ~0
    assert abs(abs(circular) - math.pi) < 0.05         # the circular mean is ~pi
    # And wrap_to_pi must keep angles in (-pi, pi]
    assert abs(S.wrap_to_pi(math.radians(190)) - math.radians(-170)) < 1e-9


def test_pure_noise_gives_no_coherence():
    """Two INDEPENDENT noise channels -> MSC ~ 0 (no spurious high-confidence bearing).
    A genuinely shared signal -> MSC ~ 1. The metric must discriminate."""
    rng = np.random.default_rng(0)
    W, N = 300, 256
    bins = list(range(10, N - 10))
    x0 = rng.standard_normal((W, N)) + 1j * rng.standard_normal((W, N))
    x1_indep = rng.standard_normal((W, N)) + 1j * rng.standard_normal((W, N))
    m_noise, _ = msc(x0, x1_indep, bins)
    assert m_noise < 0.1, f"independent noise should give low MSC, got {m_noise}"
    # positive control: shared signal with a fixed inter-channel phase
    x1_shared = x0 * np.exp(1j * 0.7) + 0.05 * (rng.standard_normal((W, N)) + 1j * rng.standard_normal((W, N)))
    m_shared, _ = msc(x0, x1_shared, bins)
    assert m_shared > 0.9, f"shared signal should give high MSC, got {m_shared}"


def test_resection_good_geometry_recovers_receiver():
    """Bearings to well-spread known transmitters recover the receiver with low GDOP."""
    true = (41.85, -87.65)
    tx = [(41.95, -87.60), (41.80, -87.90), (41.70, -87.55), (41.90, -87.80)]  # spread
    bearings = [NAV.initial_bearing_deg(true[0], true[1], t[0], t[1]) for t in tx]
    lat, lon, gdop = NAV.resection(tx, bearings)
    err_m = NAV.haversine_m(true[0], true[1], lat, lon)
    assert err_m < 50.0, f"good-geometry resection error {err_m:.1f} m too large"
    assert gdop < 10.0, f"good geometry should have modest GDOP, got {gdop:.1f}"


def test_resection_degenerate_geometry_is_ill_conditioned():
    """Two transmitters in nearly the SAME direction -> near-parallel bearings -> huge GDOP.
    One geometry cannot localize when the rays don't cross at a good angle."""
    true = (41.85, -87.65)
    tx = [(42.30, -87.70), (42.60, -87.72)]  # both nearly due north -> parallel bearings
    bearings = [NAV.initial_bearing_deg(true[0], true[1], t[0], t[1]) for t in tx]
    _, _, gdop = NAV.resection(tx, bearings)
    assert gdop > 50.0, f"parallel-bearing geometry should be ill-conditioned, GDOP={gdop:.1f}"


def _run_all():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    passed = 0
    for t in tests:
        try:
            t()
            print(f"  PASS  {t.__name__}")
            passed += 1
        except AssertionError as e:
            print(f"  FAIL  {t.__name__}: {e}")
        except Exception as e:
            print(f"  ERROR {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{passed}/{len(tests)} acceptance tests passed")
    return passed == len(tests)


if __name__ == "__main__":
    sys.exit(0 if _run_all() else 1)
