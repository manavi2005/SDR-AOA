"""Built-in array & scene presets.

Positions are ENU metres. Where a preset is a *verified* real geometry it is
labelled as such in its name/notes; the hypothetical arrays are explicitly
simulation designs. ADS-B presets use the 1090 MHz carrier (lambda = 0.275 m); the
FM preset carries the verified 0.8318 m FM-array spacing at 95.5 MHz.
"""
from __future__ import annotations

from .scene import Scene, Antenna, ReceiverGroup, Source, Reflector, NoiseModel

LAM_1090 = 299_792_458.0 / 1_090_000_000.0   # 0.27504 m


def _ants(coords, group="A", pattern="isotropic"):
    return [Antenna(id=f"RX{i+1}", pos=[float(c) for c in p], group=group,
                    pattern=pattern) for i, p in enumerate(coords)]


def _scene(name, coords, carrier=1.09e9, groups=None, sources=None,
           reflectors=None, notes="", pattern="isotropic"):
    return Scene(
        name=name, carrier_hz=carrier,
        antennas=_ants(coords, pattern=pattern),
        groups=groups or [ReceiverGroup(id="A", coherent=True)],
        sources=sources or [Source(id="AC1", kind="aircraft", az_deg=270, el_deg=5,
                                   range_m=15000, power_dbm=-60)],
        reflectors=reflectors or [],
        notes=notes,
    )


def _line(spacings_lambda, lam=LAM_1090):
    """Collinear elements along +East at the given cumulative lambda offsets."""
    return [[s * lam, 0.0, 0.0] for s in spacings_lambda]


# --------------------------------------------------------------------------- #
PRESETS = {}


def _reg(fn):
    PRESETS[fn.__name__] = fn
    return fn


@_reg
def adsb_pair():
    """VERIFIED real geometry: the coherent ADS-B pair, RX2 ~4 ft E / 10 ft S / +0.6 ft
    U of RX1 (|d| ~ 3.28 m ~ 12 lambda)."""
    return _scene("ADS-B coherent pair (verified, ~3.28 m / 12λ)",
                  [[0, 0, 0], [1.219, -3.048, 0.183]],
                  notes="Verified self-cal geometry from the ADS-B captures.")


@_reg
def half_wave_pair():
    return _scene("Half-wavelength pair (0.138 m)", _line([0, 0.5]),
                  notes="Unambiguous reference: d = λ/2, no grating lobes.")


@_reg
def long_baseline_pair():
    return _scene("Long-baseline pair (10 m / ~36λ)", [[0, 0, 0], [10, 0, 0]],
                  notes="Very fine bearing, very dense grating lobes.")


@_reg
def vernier_collinear():
    return _scene("Collinear Vernier array (0, 4λ, 9λ)", _line([0, 4, 9]),
                  notes="Coprime-ish short/long spacings resolve grating ambiguity.")


@_reg
def short_long_asymmetric():
    return _scene("Short-long asymmetric (0, 0.5λ, 6λ)", _line([0, 0.5, 6]),
                  notes="A short unambiguous baseline bootstraps a long precise one.")


@_reg
def l_array():
    lam = LAM_1090
    return _scene("Orthogonal L-array (3 el)",
                  [[0, 0, 0], [3 * lam, 0, 0], [0, 3 * lam, 0]],
                  notes="Two orthogonal baselines -> 2-D (az/el) observability.")


@_reg
def triangle():
    lam = LAM_1090
    return _scene("Three-element triangle",
                  [[0, 0, 0], [3 * lam, 0, 0], [1.5 * lam, 2.6 * lam, 0]],
                  notes="Planar triangular array.")


@_reg
def planar4():
    lam = LAM_1090
    return _scene("Four-element planar square (3λ)",
                  [[0, 0, 0], [3 * lam, 0, 0], [0, 3 * lam, 0], [3 * lam, 3 * lam, 0]],
                  notes="Coplanar: no vertical (elevation) resolution.")


@_reg
def noncoplanar4():
    lam = LAM_1090
    return _scene("Four-element NON-coplanar (adds Up)",
                  [[0, 0, 0], [3 * lam, 0, 0], [0, 3 * lam, 0], [0, 0, 2.5 * lam]],
                  notes="A vertical baseline breaks the coplanar gauge; adds elevation.")


@_reg
def nested():
    return _scene("Nested array (0,1,2,3,6,9 · 0.5λ)",
                  _line([0, 0.5, 1.0, 1.5, 3.0, 4.5]),
                  notes="Nested spacings synthesise a long difference co-array.")


@_reg
def coprime():
    return _scene("Coprime array (2&3 · λ)", _line([0, 2, 3, 4, 6]),
                  notes="Coprime union {0,2,3,4,6}λ: large co-array from few elements.")


@_reg
def fm_pair():
    return _scene("FM array (verified 0.8318 m @ 95.5 MHz)",
                  [[0, 0, 0], [0.8318, 0, 0]], carrier=95.5e6,
                  sources=[Source(id="FM1", kind="point", az_deg=300, el_deg=2,
                                  range_m=20000, power_dbm=-50)],
                  notes="Verified FM-sibling geometry (d ~ 0.265λ, under-spaced).")


@_reg
def adsb_pair_rooftop():
    """Flagship multipath demo: the ADS-B pair with a finite rooftop reflector to
    the north — the configuration that makes inter-channel phase bias visible."""
    s = adsb_pair()
    s.name = "ADS-B pair + north reflector (multipath demo)"
    # Antennas sit ~2 m above a ground plane (z0=-2) so the ground bounce is valid
    # for both elements; a north scatterer stands in for the reflector the ADS-B
    # site-map located ~due North (always contributes, direction-independent).
    s.reflectors = [
        Reflector(id="ground", kind="ground", z0=-2.0, gamma_amp=0.3,
                  gamma_phase_deg=180.0),
        Reflector(id="scatter_N", kind="point", center=[0.0, 22.0, 9.0],
                  gamma_amp=0.4, gamma_phase_deg=160.0),
        Reflector(id="wall_N", kind="finite_plane", center=[-8, 26, 11],
                  normal=[0.3, -1, 0.1], size=[34, 22], gamma_amp=0.35,
                  gamma_phase_deg=150.0, roughness_m=0.05),
    ]
    s.notes = "Level-3 multipath: ground bounce + a north point scatterer + a finite wall."
    return s


@_reg
def adsb_pair_lake():
    """Lake Michigan water multipath (near-shore receiver). A lakefront-sited ADS-B
    pair ~10 m above the water, aircraft out over the lake to the east. The specular
    water bounce (freshwater Fresnel coefficient, V-pol) adds a second path that
    biases the INTER-CHANNEL PHASE — the RF-inferred bearing — while leaving the
    decoded ADS-B position payload untouched.

    Two physical results this preset lets you reproduce:
      1. ADS-B is VERTICALLY polarized, and at the few-degree grazing angle a water
         bounce sits near the pseudo-Brewster dip, so |Gamma_V| ~ 0.4 (vs ~1.0 for
         horizontal) — the lake bounce is intrinsically weaker than a naive -1 guess.
      2. A specular bounce reflects near the LOW endpoint (the receiver). For the
         real receiver sited ~2-3 km INLAND, that point lands on land, not water —
         so Lake Michigan contributes essentially no specular bounce for airborne
         aircraft. Push the water's west edge inland (or lower the antenna) to watch
         the bounce switch on/off: that is the actual control, not aircraft azimuth."""
    s = adsb_pair()
    s.name = "ADS-B pair + Lake Michigan (water multipath)"
    s.sources = [Source(id="AC_over_lake", kind="aircraft", az_deg=95.0, el_deg=2.5,
                        range_m=22000.0, power_dbm=-62.0)]
    # Near-shore water patch: west edge ~at the antennas, extending east over the lake.
    s.reflectors = [
        Reflector(id="lake_michigan", kind="rooftop", z0=-10.0,
                  center=[2500.0, 0.0, -10.0], size=[9000.0, 12000.0],
                  material="water_fresh", pol="V", roughness_m=0.08),
    ]
    s.notes = ("Level-2 specular bounce off Lake Michigan (freshwater Fresnel, V-pol, "
               "wind-roughened). Biases the RF-inferred bearing only — NOT the decoded "
               "ADS-B position. V-pol pseudo-Brewster keeps |Gamma|~0.4; an inland "
               "receiver moves the specular point onto land, muting the lake.")
    return s


@_reg
def libresdr_pair():
    """LibreSDR (Zynq-7020 / AD9363-as-AD9361) coherent 2-channel pair at the verified
    ~3.28 m baseline. The point of this preset vs the RTL-SDR pair is HARDWARE: the
    AD9361's two RX share one synthesizer, so the pair is phase-coherent off a single
    chip (no software clock-sync, no free-running LO), and the usable sample rate is
    ~20 MSPS (up to 61.44) instead of 2.4 — ~8x the bandwidth, which is what resolves
    the 0.5 us ADS-B pulse edges and sub-sample delay that 2.4 MSPS cannot.

    VERIFY on real hardware: LibreSDR ships an AD9363 *configured as* an AD9361, so
    genuine 2x2 phase-coherent RX is not guaranteed by the datasheet — confirm the LO
    is actually shared across both RX before trusting coherent phase. More than two
    coherent channels needs several AD9361s with an external clock + LO distribution;
    it is NOT inherent (matches the 'more antennas' hardware question)."""
    s = adsb_pair()
    s.name = "LibreSDR coherent pair (Zynq-7020, ~3.28 m / 12λ, 20 MSPS)"
    s.sample_rate_hz = 20_000_000.0          # realistic stock LibreSDR rate (vs 2.4 RTL)
    s.notes = ("Coherent 2-ch off one AD9361 (shared RX LO); ~20 MSPS (<=61.44). "
               "8x the RTL-SDR bandwidth resolves pulse-edge/sub-sample timing. "
               "Confirm true 2x2 coherence on the AD9363-as-AD9361 board before relying on it.")
    return s


@_reg
def libresdr_quad_synced():
    """HYPOTHETICAL 4-channel LibreSDR array: two LibreSDR boards (2 RX each) sharing an
    external reference clock + LO. Non-coplanar 4-element geometry (rank 3 -> elevation).
    Honest model of the limitation: the two RX on the SAME board are coherent (group A/B
    internally), but the two BOARDS are only coherent if the external clock/LO are truly
    distributed — modelled here as a small residual inter-board phase offset + jitter, NOT
    perfect coherence. This is the configuration to study before buying hardware."""
    s = Scene(name="LibreSDR 4-ch (2 boards, ext-clock synced) — simulation",
              carrier_hz=1.09e9, sample_rate_hz=20_000_000.0)
    lam = LAM_1090
    # board 1 (RX1,RX2) coherent group A; board 2 (RX3,RX4) group B, near-coherent via ext clock
    s.antennas = [
        Antenna(id="RX1", pos=[0.0, 0.0, 0.0], group="A"),
        Antenna(id="RX2", pos=[12.0 * lam, 0.0, 0.0], group="A"),
        Antenna(id="RX3", pos=[0.0, 6.0 * lam, 0.0], group="B"),
        Antenna(id="RX4", pos=[4.0 * lam, 3.0 * lam, 2.5 * lam], group="B"),
    ]
    s.groups = [
        ReceiverGroup(id="A", coherent=True),
        # second board: external-clock sync is imperfect -> small residual offset + jitter
        ReceiverGroup(id="B", coherent=True, phase_offset_deg=0.0,
                      lo_offset_hz=5.0, phase_noise_deg=3.0),
    ]
    s.sources = [Source(id="AC1", kind="aircraft", az_deg=270, el_deg=8, range_m=15000)]
    s.notes = ("Simulation only. Two coherent 2-ch boards; inter-board coherence modelled "
               "as a residual 5 Hz LO offset + 3 deg jitter (NOT perfect). Non-coplanar -> "
               "rank 3 (elevation). Tests whether external-clock sync is good enough.")
    return s


@_reg
def adsb_pair_rx3():
    """The pair plus an INDEPENDENT (free-running) 3rd dongle — shows a non-coherent
    group (LO offset, phase noise) that cannot be software-synced."""
    s = adsb_pair()
    s.name = "ADS-B pair + independent RX3 (non-coherent)"
    s.antennas.append(Antenna(id="RX3", pos=[2.0, -1.0, 0.3], group="B"))
    s.groups.append(ReceiverGroup(id="B", coherent=False, lo_offset_hz=2053.0,
                                  phase_noise_deg=25.0))
    s.notes = "RX3 is a free-running dongle (+2 kHz LO) — not phase-coherent."
    return s


def list_presets():
    out = []
    for key, fn in PRESETS.items():
        sc = fn()
        out.append({"key": key, "name": sc.name, "n_antennas": len(sc.antennas),
                    "carrier_hz": sc.carrier_hz, "notes": (fn.__doc__ or "").strip()})
    return out


def get_preset(key: str) -> Scene:
    if key not in PRESETS:
        raise KeyError(key)
    return PRESETS[key]()
