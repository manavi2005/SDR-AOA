"""Weak-signal detection engine (pure NumPy/SciPy).

Carrier-assisted coherent detection of a known waveform in complex AWGN. Coherent
integration over N = T*fs samples gives up to 10log10(N) dB of gain, but a carrier
prediction error df walks the phase off, scaling the coherent sum by sinc(df*T);
multi-channel coherent combining adds 10log10(n_ch). ROC (Pd vs Pfa) uses the
Gaussian coherent-detection model Pd = Q(Q^-1(Pfa) - sqrt(2*SNR_out)). Includes
the honest controls: wrong-carrier (coherence lost -> incoherent sqrt(N) gain) and
random-time (no alignment -> no gain, ROC at chance).
"""
from __future__ import annotations

import numpy as np
from scipy.special import ndtr, ndtri


def _pd(pfa: np.ndarray, snr_lin: float) -> np.ndarray:
    thr = ndtri(1.0 - np.clip(pfa, 1e-12, 1 - 1e-12))
    d = np.sqrt(2.0 * max(snr_lin, 0.0))
    return ndtr(d - thr)


def analyze(snr_db: float, int_time_us: float, fs_hz: float,
            carrier_err_hz: float, n_channels: int = 1, target_pfa: float = 1e-3):
    snr0 = 10 ** (snr_db / 10.0)                 # per-sample SNR (linear)
    T = int_time_us * 1e-6
    N = max(1.0, T * fs_hz)
    sinc = abs(np.sinc(carrier_err_hz * T))      # np.sinc(x) = sin(pi x)/(pi x)

    # post-integration SNR for each processing condition (linear)
    conds = {
        "coherent (multi-ch)": snr0 * N * sinc ** 2 * n_channels,
        "coherent (1 ch)": snr0 * N * sinc ** 2,
        "wrong-carrier (incoh)": snr0 * np.sqrt(N) * n_channels,
        "random-time (control)": snr0,
    }
    pfa = np.logspace(-4, 0, 80)
    roc = {k: [float(x) for x in _pd(pfa, v)] for k, v in conds.items()}
    pd_at = {k: float(_pd(np.array([target_pfa]), v)[0]) for k, v in conds.items()}
    gain_db = {k: 10 * np.log10(v / snr0 + 1e-12) for k, v in conds.items()}
    return {
        "pfa": [float(x) for x in pfa], "roc": roc, "pd_at_target": pd_at,
        "target_pfa": target_pfa, "gain_db": {k: float(v) for k, v in gain_db.items()},
        "n_samples": float(N), "sinc": float(sinc),
        "snr_out_db": {k: float(10 * np.log10(v + 1e-12)) for k, v in conds.items()},
    }


def pd_vs_snr(int_time_us: float, fs_hz: float, carrier_err_hz: float,
              n_channels: int, pfa: float = 1e-3):
    """Detection probability vs input SNR for the coherent detector + controls."""
    snr_db = np.linspace(-30, 5, 60)
    T = int_time_us * 1e-6
    N = max(1.0, T * fs_hz)
    sinc = abs(np.sinc(carrier_err_hz * T))
    out = {"snr_db": [float(x) for x in snr_db]}
    for key, g in {
        "coherent (multi-ch)": N * sinc ** 2 * n_channels,
        "coherent (1 ch)": N * sinc ** 2,
        "wrong-carrier (incoh)": np.sqrt(N) * n_channels,
    }.items():
        out[key] = [float(_pd(np.array([pfa]), 10 ** (s / 10.0) * g)[0]) for s in snr_db]
    return out
