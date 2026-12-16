# SDR + AoA

Software-defined-radio angle-of-arrival research, in two self-contained sub-projects:

- **[`ie497_hls_sdr_aoa/`](ie497_hls_sdr_aoa/)** — continuous-FM two-channel AoA: an FFT-based estimator in C++/HLS (CPU validation plus an FPGA path), with provenance-tagged analysis of a real FM-band capture.
- **[`ie497_adsb_aoa/`](ie497_adsb_aoa/)** — coherent two-channel 1090 MHz ADS-B AoA: per-burst inter-antenna phase on aircraft signals, self-calibrating array geometry, collision separation, and physical-layer spoof detection.

Each folder is self-contained, with its own `README.md`, `AGENTS.md`, and `CLAUDE.md`.
