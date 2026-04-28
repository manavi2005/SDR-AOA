#pragma once
#include <string>
#include <vector>

// One row of sweep results
struct SweepResult {
    float f_carrier_hz;   // Carrier frequency (Hz)
    float lambda_m;       // Wavelength = c / f_carrier (meters)
    float theta_true_deg; // True angle of arrival (degrees)
    float theta_est_deg;  // Estimated angle of arrival (degrees)
    float dphi_true;      // True phase difference (radians)
    float dphi_est;       // Estimated phase difference (radians)
    float error_deg;      // |theta_est - theta_true| (degrees)
};

// Run a sweep over multiple carrier frequencies at a fixed true AoA angle.
// For each frequency, generates synthetic IQ data, runs the FFT-based estimator,
// and records results.
//
// Parameters:
//   freqs_hz     - list of carrier frequencies to test (Hz)
//   theta_deg    - true angle of arrival to simulate (degrees)
//   N            - FFT length (number of IQ samples)
//   k0           - frequency bin for the tone (must be < N/2)
//   noise        - noise standard deviation added to IQ samples
//   d            - antenna spacing in meters
//
// Returns a vector of SweepResult, one per frequency.
std::vector<SweepResult> run_frequency_sweep(
    const std::vector<float>& freqs_hz,
    float theta_deg,
    int N = 1024,
    int k0 = 64,
    float noise = 0.01f,
    float d = 0.15f);

// Print a nicely formatted table of sweep results to stdout.
void print_sweep_table(const std::vector<SweepResult>& results);

// Save sweep results to a CSV file for MATLAB visualization.
// Columns: f_carrier_hz, lambda_m, theta_true_deg, theta_est_deg,
//          dphi_true, dphi_est, error_deg
void save_sweep_csv(const std::vector<SweepResult>& results,
                    const std::string& filename);
