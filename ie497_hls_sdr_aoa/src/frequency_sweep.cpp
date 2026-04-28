// frequency_sweep.cpp
// Runs the FFT-based AoA estimator across multiple carrier frequencies
// with a fixed true angle of arrival, and optionally saves results to CSV.
//
// Signal processing flow (for non-experts):
//  1. Pick a carrier frequency f and compute wavelength lambda = c / f
//  2. Convert the true AoA angle theta into a phase offset:
//       dphi = 2*pi * d * sin(theta) / lambda
//     This models the extra path length a wave travels to reach antenna 2
//     compared to antenna 1.
//  3. Generate two complex IQ channels: ch1 = tone, ch2 = same tone shifted by dphi
//  4. Run FFT on both channels to find the dominant frequency bin (peak)
//  5. Measure the phase at the peak bin for each channel
//  6. Phase difference dphi_est = phase(ch2) - phase(ch1)
//  7. Convert back to angle: theta_est = asin(dphi_est * lambda / (2*pi*d))

#include "frequency_sweep.h"
#include "signal_gen.h"
#include "golden.h"
#include <iostream>
#include <fstream>
#include <iomanip>
#include <cmath>

static const float PI = 3.14159265358979323846f;
static const float C  = 299792458.0f;  // speed of light (m/s)

std::vector<SweepResult> run_frequency_sweep(
    const std::vector<float>& freqs_hz,
    float theta_deg,
    int N,
    int k0,
    float noise,
    float d)
{
    std::vector<SweepResult> results;

    for (float f : freqs_hz) {
        // Step 1: compute wavelength
        float lambda = C / f;

        // Step 2: compute true phase offset from AoA geometry
        float theta_rad = theta_deg * PI / 180.0f;
        float dphi_true = (2.0f * PI * d * std::sin(theta_rad)) / lambda;

        // Step 3: generate synthetic two-channel IQ data
        std::vector<std::complex<float>> ch1, ch2;
        generate_two_channel_tone(N, k0, 1.0f, dphi_true, noise, ch1, ch2);

        // Steps 4-7: run FFT estimator
        GoldenResult res = run_golden(ch1, ch2, f, d);

        float theta_est_deg = res.theta * 180.0f / PI;

        SweepResult sr;
        sr.f_carrier_hz   = f;
        sr.lambda_m       = lambda;
        sr.theta_true_deg = theta_deg;
        sr.theta_est_deg  = theta_est_deg;
        sr.dphi_true      = dphi_true;
        sr.dphi_est       = res.dphi;
        sr.error_deg      = std::fabs(theta_est_deg - theta_deg);
        results.push_back(sr);
    }
    return results;
}

void print_sweep_table(const std::vector<SweepResult>& results) {
    // Print a formatted table header
    std::cout << "\n=== Frequency Sweep Results ===\n";
    std::cout << std::left
              << std::setw(14) << "Freq (MHz)"
              << std::setw(14) << "Lambda (m)"
              << std::setw(16) << "True AoA (deg)"
              << std::setw(16) << "Est AoA (deg)"
              << std::setw(14) << "dphi_true"
              << std::setw(14) << "dphi_est"
              << std::setw(12) << "Error (deg)"
              << "\n";
    std::cout << std::string(100, '-') << "\n";

    for (const auto& r : results) {
        std::cout << std::left << std::fixed << std::setprecision(3)
                  << std::setw(14) << r.f_carrier_hz / 1e6f
                  << std::setw(14) << r.lambda_m
                  << std::setw(16) << r.theta_true_deg
                  << std::setw(16) << r.theta_est_deg
                  << std::setw(14) << r.dphi_true
                  << std::setw(14) << r.dphi_est
                  << std::setw(12) << r.error_deg
                  << "\n";
    }
    std::cout << "\n";
}

void save_sweep_csv(const std::vector<SweepResult>& results,
                    const std::string& filename)
{
    std::ofstream f(filename);
    if (!f.is_open()) {
        std::cerr << "[ERROR] Could not open CSV file: " << filename << "\n";
        return;
    }
    // Write CSV header
    f << "f_carrier_hz,lambda_m,theta_true_deg,theta_est_deg,"
         "dphi_true,dphi_est,error_deg\n";
    for (const auto& r : results) {
        f << std::fixed << std::setprecision(6)
          << r.f_carrier_hz   << ","
          << r.lambda_m       << ","
          << r.theta_true_deg << ","
          << r.theta_est_deg  << ","
          << r.dphi_true      << ","
          << r.dphi_est       << ","
          << r.error_deg      << "\n";
    }
    std::cout << "[INFO] Sweep results saved to: " << filename << "\n";
}
