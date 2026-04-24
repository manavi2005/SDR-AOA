# 2-Channel FFT Phase-Difference AoA Estimator (Vitis HLS Style)

This project implements a minimal, working 2-channel Angle-of-Arrival (AoA) estimator using FFT phase difference, suitable for Vitis HLS and CPU simulation. It generates synthetic IQ data with a physically correct phase offset (based on AoA), computes FFTs, finds the peak bin, estimates phase difference, and calculates AoA. Both a portable C++ golden model and a Vitis HLS-style kernel (with testbench) are provided.

## Phase Difference and Angle of Arrival (AoA)
For two antennas spaced by distance `d`, a plane wave arriving at angle `theta` (relative to broadside) creates a phase difference between channels:

    dphi = (2 * pi * d * sin(theta)) / lambda

where:
- `dphi` is the phase difference (radians)
- `d` is antenna spacing (meters)
- `theta` is the angle of arrival (radians)
- `lambda` is the wavelength = c / fcarrier (meters)
- `c` is the speed of light (299792458 m/s)
- `fcarrier` is the carrier frequency (Hz)

**Physically valid AoA:** Only values of `theta` where |sin(theta)| <= lambda/(2*d) are valid (otherwise dphi would be outside [-pi, pi] or ambiguous). For typical spacings (d < lambda), this covers the full [-90, 90] degree range. For larger spacings, spatial aliasing occurs.

## Features
- Generates two-channel IQ data with physically correct phase offset for a given AoA
- Computes FFT, detects peak, estimates phase difference and AoA
- Includes a CPU golden reference and a Vitis HLS-compatible kernel
- Simple iterative radix-2 FFT (no external dependencies)

## Build & Run (CPU Golden Model)
```sh
mkdir build && cd build
cmake .. && cmake --build . -j
./aoa_demo --help
./aoa_demo
```

The program prints: k0, k_peak, theta_true (deg), theta_est (deg), abs_error (deg), dphi_true, dphi_est, dphi_error.

## Run HLS-Style Testbench
```sh
./aoa_tb
```
Prints PASS/FAIL and returns 0/1. Compares HLS kernel output to golden reference.

## Vitis HLS Usage (Optional)
- The `hls/run_hls.tcl` script shows how to use the kernel in Vitis HLS GUI/CLI.
- **Note:** This project runs in C simulation style and does not require an FPGA board or Vitis HLS install.

## File Structure
- `src/` - CPU golden model, FFT, signal generation, math utils
- `hls/` - HLS kernel, testbench, types, TCL script
- `scripts/` - (Optional) Python plotting
- `output/` - Generated logs/results

## Extending
- To use streaming AXI interfaces, adapt `aoa_top` to use HLS streams.

## Default Parameters
The default parameters produce a non-clamped AoA (e.g., ~30 degrees). You can set `--theta_deg` to any value in the physically valid range (typically -80 to +80 degrees for d=0.2m, fcarrier=100MHz).
