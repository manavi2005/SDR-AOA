"""Mode-S / ADS-B waveform engine (pure NumPy).

Generates the Mode-S extended-squitter waveform at an arbitrary sample rate:
an 8 us preamble (pulses at 0.0, 1.0, 3.5, 4.5 us) followed by 112 PPM data
bits (1 us/bit; a '1' puts its 0.5 us pulse in the first half, a '0' in the
second half). Supports overlapping transmissions (collisions) with independent
timing, power and carrier offset, additive noise, a preamble correlator and a
CRC-exact decoder. Synthetic only — no recordings are used.
"""
from __future__ import annotations

import numpy as np

PREAMBLE_US = [0.0, 1.0, 3.5, 4.5]      # pulse start times (us)
PULSE_US = 0.5                           # pulse width (us)
N_BITS = 112                             # extended squitter
BIT_US = 1.0
FRAME_US = 8.0 + N_BITS * BIT_US         # preamble + data

# Mode-S CRC generator (0x1FFF409) as 25 bits, MSB first
_G = [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1, 0, 0, 0, 0, 0, 0, 1, 0, 0, 1]


def crc_remainder(bits: list[int]) -> list[int]:
    """Mode-S parity remainder of a 112-bit frame; all-zero == valid (DF17)."""
    msg = list(bits)
    for i in range(len(msg) - 24):
        if msg[i]:
            for j in range(25):
                msg[i + j] ^= _G[j]
    return msg[-24:]


def valid_frame(seed: int = 0) -> list[int]:
    """88 pseudo-random data bits + a 24-bit parity so the frame CRC-checks."""
    rng = np.random.default_rng(seed)
    data = list(rng.integers(0, 2, 88).astype(int))
    bits = data + [0] * 24
    par = crc_remainder(bits)
    return data + par


def _envelope(bits: list[int], fs: float) -> np.ndarray:
    """OOK amplitude envelope of one Mode-S frame at sample rate fs (Hz)."""
    n = int(round(FRAME_US * 1e-6 * fs))
    env = np.zeros(n)
    sps_us = fs * 1e-6                     # samples per microsecond

    def pulse(t0_us):
        a = int(round(t0_us * sps_us)); b = int(round((t0_us + PULSE_US) * sps_us))
        env[a:min(b, n)] = 1.0

    for t in PREAMBLE_US:
        pulse(t)
    for k, bit in enumerate(bits):
        t0 = 8.0 + k * BIT_US + (0.0 if bit else PULSE_US)
        pulse(t0)
    return env


def generate(fs: float, sources: list[dict], noise_db: float = -20.0,
             pad_us: float = 4.0, seed: int = 0):
    """Composite complex IQ of one or more overlapping frames.

    Each source: {bits?, t0_us, amp_db, cfo_hz, seed?}. Returns time axis (us),
    complex IQ, and the per-source (bits, t0_us) used.
    """
    span_us = FRAME_US + max((s.get("t0_us", 0.0) for s in sources), default=0.0) + 2 * pad_us
    n = int(round(span_us * 1e-6 * fs))
    t = np.arange(n) / fs
    iq = np.zeros(n, dtype=complex)
    used = []
    for s in sources:
        bits = s.get("bits") or valid_frame(int(s.get("seed", seed)))
        env = _envelope(bits, fs)
        t0 = int(round((s.get("t0_us", 0.0) + pad_us) * 1e-6 * fs))
        amp = 10 ** (s.get("amp_db", 0.0) / 20.0)
        cfo = s.get("cfo_hz", 0.0)
        seg = env * amp
        ph = np.exp(1j * 2 * np.pi * cfo * (np.arange(len(seg)) / fs))
        a, b = t0, min(t0 + len(seg), n)
        iq[a:b] += (seg[: b - a]) * ph[: b - a]
        used.append({"bits": bits, "t0_us": s.get("t0_us", 0.0)})
    sigma = 10 ** (noise_db / 20.0)
    rng = np.random.default_rng(seed + 777)
    iq = iq + sigma * (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
    return t * 1e6, iq, used


def preamble_template(fs: float) -> np.ndarray:
    tn = int(round(8.0 * 1e-6 * fs))
    tmpl = np.zeros(tn)
    sps_us = fs * 1e-6
    for t0 in PREAMBLE_US:
        a = int(round(t0 * sps_us)); b = int(round((t0 + PULSE_US) * sps_us))
        tmpl[a:min(b, tn)] = 1.0
    tmpl -= tmpl.mean()
    return tmpl


def preamble_corr(iq: np.ndarray, fs: float) -> np.ndarray:
    """Normalised sliding correlation of |IQ| with the preamble template."""
    mag = np.abs(iq)
    tmpl = preamble_template(fs)
    c = np.correlate(mag - mag.mean(), tmpl, mode="valid")
    return c / (np.linalg.norm(tmpl) * (np.std(mag) * np.sqrt(len(tmpl)) + 1e-9))


def decode(iq: np.ndarray, fs: float) -> dict:
    """Detect the strongest preamble, sample the 112 bits, check CRC."""
    corr = preamble_corr(iq, fs)
    if len(corr) == 0:
        return {"detected": False}
    start = int(np.argmax(corr))
    peak = float(corr[start])
    mag = np.abs(iq)
    sps_us = fs * 1e-6
    bits = []
    for k in range(N_BITS):
        base = start + (8.0 + k * BIT_US) * sps_us
        a0, a1 = int(base), int(base + PULSE_US * sps_us)
        b0, b1 = a1, int(base + BIT_US * sps_us)
        e1 = mag[a0:a1].sum() if a1 <= len(mag) else 0.0
        e0 = mag[b0:b1].sum() if b1 <= len(mag) else 0.0
        bits.append(1 if e1 >= e0 else 0)
    crc_ok = sum(crc_remainder(bits)) == 0
    return {"detected": True, "peak": peak, "start_us": start / sps_us,
            "bits": bits, "crc_ok": crc_ok}
