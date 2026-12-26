"""Analytical validation of the SDR Studio engine.

Every load-bearing physics claim is checked against a closed-form or a controlled
numerical ground truth. Runs with pytest *or* standalone:

    python tests/test_engine.py        # prints PASS/FAIL per check, exits non-zero on failure
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sdr_studio.engine import (scene as S, geometry as geom, propagation as prop,
                               beamforming as bf, localization as loc,
                               observability as obs, presets)

LAM = 299_792_458.0 / 1.09e9


def _pair_scene(dx=1.0):
    return S.Scene(carrier_hz=1.09e9,
                   antennas=[S.Antenna(id="RX1", pos=[0, 0, 0]),
                             S.Antenna(id="RX2", pos=[dx, 0, 0])],
                   groups=[S.ReceiverGroup(id="A")])


def test_unit_vector_convention():
    # az=90 (East) at el=0 -> +East; az=0 (North) -> +North; el=90 -> +Up
    assert np.allclose(geom.unit_vector(90, 0), [1, 0, 0], atol=1e-9)
    assert np.allclose(geom.unit_vector(0, 0), [0, 1, 0], atol=1e-9)
    assert np.allclose(geom.unit_vector(0, 90), [0, 0, 1], atol=1e-9)


def test_far_field_interchannel_phase():
    # A baseline b along East, source from East at broadside: dphi = k*b (exactly).
    sc = _pair_scene(dx=0.5 * LAM)      # half wavelength
    pos = geom.positions(sc)
    a = geom.steering_far_field(pos, 90, 0, LAM)
    dphi = np.angle(a[1] * np.conj(a[0]))
    assert abs(dphi - math.pi) < 1e-9   # k*(λ/2) = π


def test_near_field_reduces_to_far_field():
    # finite-range steering -> far-field as range grows large
    sc = _pair_scene(dx=3.0)
    pos = geom.positions(sc)
    az, el = 255.0, 7.0
    far = geom.steering_far_field(pos, az, el, LAM)
    far_rel = np.angle(far[1] * np.conj(far[0]))
    for R, tol in [(1e4, 2e-2), (1e6, 2e-4)]:
        s = np.array(geom.unit_vector(az, el)) * R
        near = geom.steering_near_field(pos, s, LAM)
        near_rel = np.angle(near[1] * np.conj(near[0]))
        assert abs((near_rel - far_rel + np.pi) % (2 * np.pi) - np.pi) < tol


def test_grating_lobe_count():
    g = geom.grating_lobes(12.0 * LAM, LAM)
    assert abs(g["d_over_lambda"] - 12.0) < 1e-6
    assert g["n_grating"] == 24                       # 12 orders each side
    assert g["spacing_deg_broadside"] < 5.0           # ~4.8 deg near broadside


def test_measurement_rank():
    # collinear -> rank 1; planar -> 2; non-coplanar -> 3
    assert geom.measurement_rank(geom.positions(presets.vernier_collinear())) == 1
    assert geom.measurement_rank(geom.positions(presets.planar4())) == 2
    assert geom.measurement_rank(geom.positions(presets.noncoplanar4())) == 3


def test_free_space_direct_phase():
    # single direct path: channel phase = -k r (mod 2π) at an antenna
    sc = _pair_scene(dx=2.0)
    s = np.array([0.0, 20000.0, 0.0])    # due north, far
    H = prop.channel_vector(sc, s, level=1)
    r0 = np.linalg.norm(s - geom.positions(sc)[0])
    expect = (-2 * np.pi / LAM * r0) % (2 * np.pi)
    got = np.angle(H[0]) % (2 * np.pi)
    assert abs((got - expect + np.pi) % (2 * np.pi) - np.pi) < 1e-6


def test_image_source_two_ray_ground():
    # Classic two-ray: known excess delay for a flat ground reflection.
    sc = S.Scene(carrier_hz=1.09e9,
                 antennas=[S.Antenna(id="RX1", pos=[0, 0, 10.0])],
                 groups=[S.ReceiverGroup(id="A")],
                 reflectors=[S.Reflector(id="g", kind="ground", z0=0.0,
                                         gamma_amp=1.0, gamma_phase_deg=0.0)])
    s = np.array([0.0, 1000.0, 50.0])    # source 50 m up, 1 km north
    taps = prop.impulse_taps(sc, 0, s, level=2)
    assert len(taps) == 2                # direct + ground image
    p = np.array([0, 0, 10.0])
    r_direct = np.linalg.norm(s - p)
    s_img = np.array([0, 1000.0, -50.0])  # mirror in z=0
    r_refl = np.linalg.norm(s_img - p)
    excess = (r_refl - r_direct) / 299_792_458.0 * 1e9
    got = max(t["excess_ns"] for t in taps)
    assert abs(got - excess) < 1e-6


def test_reflection_visibility_finite_surface():
    # a tiny finite reflector off to the side should NOT produce a valid specular path
    sc = S.Scene(carrier_hz=1.09e9,
                 antennas=[S.Antenna(id="RX1", pos=[0, 0, 2.0])],
                 groups=[S.ReceiverGroup(id="A")],
                 reflectors=[S.Reflector(id="w", kind="finite_plane",
                                         center=[500, 0, 5], normal=[-1, 0, 0],
                                         size=[1.0, 1.0], gamma_amp=1.0)])
    s = np.array([0.0, 1000.0, 50.0])
    taps = prop.impulse_taps(sc, 0, s, level=3)
    assert len(taps) == 1                # only the direct path is valid


def test_mrc_combining_gain():
    # equal-power coherent copies -> MRC gives 10log10(N) dB over one channel
    sc = presets.planar4()
    for src in sc.sources:
        src.power_dbm = -60
    w = bf.weights(sc, "mrc", desired_idx=0)
    a = bf.steer(sc, *bf._dir_of_source(sc, sc.sources[0]))
    # coherent array gain |w^H a|^2 / (w^H w) == N for matched MRC
    wng = np.abs(np.vdot(w, a)) ** 2 / np.vdot(w, w).real
    assert abs(10 * np.log10(wng) - 10 * np.log10(len(a))) < 1e-6


def test_zf_nulls_interferer_exactly():
    sc = presets.planar4()
    sc.sources = [S.Source(id="D", az_deg=270, el_deg=5, range_m=15000),
                  S.Source(id="I", az_deg=200, el_deg=5, range_m=15000)]
    w = bf.weights(sc, "zf", desired_idx=0, interferer_idx=[1])
    a_d = bf.steer(sc, *bf._dir_of_source(sc, sc.sources[0]))
    a_i = bf.steer(sc, *bf._dir_of_source(sc, sc.sources[1]))
    assert abs(np.vdot(w, a_d) - 1.0) < 1e-6          # distortionless
    assert abs(np.vdot(w, a_i)) < 1e-6                # exact null


def test_localization_recovers_receiver():
    # noiseless, no structured error -> estimate ≈ truth
    sc = presets.noncoplanar4()
    ac = loc.draw_traffic(60, seed=1)
    true = [40.0, -25.0, 0.0]
    sim = loc.simulate(sc, ac, true, phase_noise_deg=0.0, seed=2)
    est = loc.localize(sim, prior_half_m=200, n_grid=21, n_starts=4)
    err = math.hypot(est["est_E"] - true[0], est["est_N"] - true[1])
    assert err < 5.0


def test_structured_error_biases_but_crlb_small():
    # inject a directional phase error: estimate is systematically wrong while the
    # thermal CRLB stays small (the "precise but wrong" demonstration).
    sc = presets.adsb_pair()
    ac = loc.draw_traffic(80, seed=3)
    true = [0.0, 0.0, 0.0]
    sim = loc.simulate(sc, ac, true, phase_noise_deg=4.0,
                       struct_amp_deg=60.0, struct_az_deg=0.0, seed=4)
    est = loc.localize(sim, prior_half_m=500, n_grid=25, n_starts=6)
    bias = math.hypot(est["est_E"] - true[0], est["est_N"] - true[1])
    fish = loc.fisher(sim, [est["est_E"], est["est_N"], 0.0], sigma_deg=4.0)
    assert bias > 20.0                                 # systematically wrong
    assert fish["crlb_sigma_N_m"] < bias               # yet formally "precise"


def test_gauge_degeneracy_present_and_broken():
    # collinear: severely ill-conditioned with a near-degenerate (weakly observable)
    # direction. A non-coplanar array breaks it -> much better conditioning.
    scl = presets.vernier_collinear()
    sim_l = loc.simulate(scl, loc.draw_traffic(60, seed=5), [0, 0, 0],
                         phase_noise_deg=6.0, seed=6)
    a_l = obs.analyze(sim_l)
    assert a_l["near_gauge_freedoms"] >= 1             # a near-null direction exists
    assert a_l["condition_number"] > 50                # poorly conditioned

    scn = presets.noncoplanar4()
    sim_n = loc.simulate(scn, loc.draw_traffic(60, seed=5), [0, 0, 0],
                         phase_noise_deg=6.0, seed=6)
    a_n = obs.analyze(sim_n)
    assert a_n["condition_number"] < a_l["condition_number"]   # gauge broken


def test_scene_roundtrip():
    sc = presets.adsb_pair_rooftop()
    sc2 = S.Scene.from_json(sc.to_json())
    assert sc2.name == sc.name
    assert len(sc2.antennas) == len(sc.antennas)
    assert len(sc2.reflectors) == len(sc.reflectors)
    assert abs(sc2.wavelength_m - sc.wavelength_m) < 1e-12


def test_fresnel_grazing_and_metal_limits():
    """Fresnel reflection coefficient: at grazing incidence both polarizations -> -1
    (|G|~1, phase~180); a near-perfect conductor reflects ~fully at all angles."""
    # grazing -> 0: |G| -> 1 and phase -> 180 for both H and V
    for pol in ("H", "V"):
        g = prop._fresnel_gamma("water_fresh", math.radians(0.05), pol, LAM)
        assert abs(g) > 0.95
        assert abs(abs(math.degrees(np.angle(g))) - 180.0) < 5.0
    # metal ~ PEC: |G| ~ 1 at a steep angle (H -> -1 / 180 deg, V -> +1 / 0 deg)
    assert abs(abs(prop._fresnel_gamma("metal", math.radians(45), "V", LAM)) - 1.0) < 1e-3
    assert abs(abs(prop._fresnel_gamma("metal", math.radians(45), "H", LAM)) - 1.0) < 1e-3


def test_water_bounce_vpol_pseudo_brewster():
    """ADS-B is vertically polarized; at a few-degree grazing a freshwater bounce is
    near the pseudo-Brewster dip, so |G_V| is markedly below |G_H|. And the lake path
    perturbs inter-channel phase without altering the direct (geometry) path."""
    gV = abs(prop._fresnel_gamma("water_fresh", math.radians(6), "V", LAM))
    gH = abs(prop._fresnel_gamma("water_fresh", math.radians(6), "H", LAM))
    assert gV < 0.6 < gH                      # vertical strongly suppressed vs horizontal
    sc = presets.get_preset("adsb_pair_lake")
    src = sc.sources[0].position_enu(0.0)
    with_lake = np.array(prop.inter_channel(sc, src, level=2)["dphi_deg"])
    sc0 = presets.get_preset("adsb_pair_lake"); sc0.reflectors = []
    no_mp = np.array(prop.inter_channel(sc0, src, level=1)["dphi_deg"])
    assert with_lake.shape == no_mp.shape and len(with_lake) == 2
    bias = with_lake - no_mp
    assert abs(bias[0]) < 1e-6                 # reference antenna unchanged
    assert 0.05 < abs(bias[1]) < 30.0         # a real but bounded bearing-phase bias


# --------------------------------------------------------------------------- #
def _run_standalone():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    n_fail = 0
    for fn in fns:
        try:
            fn()
            print(f"PASS  {fn.__name__}")
        except Exception as e:  # noqa: BLE001
            n_fail += 1
            print(f"FAIL  {fn.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(fns) - n_fail}/{len(fns)} checks passed")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(_run_standalone())
