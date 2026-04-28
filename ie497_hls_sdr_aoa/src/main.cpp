#include <iostream>
#include <vector>
#include <complex>
#include <cstring>
#include <cstdlib>
#include <cmath>
#include "signal_gen.h"
#include "golden.h"
#include "frequency_sweep.h"

void print_help() {
    std::cout << "Usage: ./aoa_demo [options]\n"
              << "  --N <int>            FFT length (default 1024)\n"
              << "  --k0 <int>           Tone bin (default 64)\n"
              << "  --theta_deg <float>  True AoA in degrees (default 30)\n"
              << "  --dphi <float>       True phase offset (rad, overrides --theta_deg)\n"
              << "  --noise <float>      Noise stddev (default 0.01)\n"
              << "  --fcarrier <Hz>      Carrier freq for single run (default 1e8)\n"
              << "  --d <m>              Antenna spacing (default 0.15)\n"
              << "  --sweep              Run frequency sweep (300/600/900 MHz)\n"
              << "  --csv <file>         Save sweep results to CSV file\n"
              << "  --help               Show this help\n";
}

int main(int argc, char** argv) {
    int N = 1024;
    int k0 = 64;
    float theta_true_deg = 30.0f;
    float dphi_true = NAN;
    float noise = 0.01f;
    float fcarrier = 1e8f;
    float d = 0.15f;
    bool dphi_override = false;
    bool do_sweep = false;
    std::string csv_file = "";

    for (int i = 1; i < argc; ++i) {
        if (!strcmp(argv[i], "--N") && i+1 < argc) N = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--k0") && i+1 < argc) k0 = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--theta_deg") && i+1 < argc) theta_true_deg = atof(argv[++i]);
        else if (!strcmp(argv[i], "--dphi") && i+1 < argc) { dphi_true = atof(argv[++i]); dphi_override = true; }
        else if (!strcmp(argv[i], "--noise") && i+1 < argc) noise = atof(argv[++i]);
        else if (!strcmp(argv[i], "--fcarrier") && i+1 < argc) fcarrier = atof(argv[++i]);
        else if (!strcmp(argv[i], "--d") && i+1 < argc) d = atof(argv[++i]);
        else if (!strcmp(argv[i], "--sweep")) do_sweep = true;
        else if (!strcmp(argv[i], "--csv") && i+1 < argc) csv_file = argv[++i];
        else if (!strcmp(argv[i], "--help")) { print_help(); return 0; }
        else { std::cerr << "Unknown arg: " << argv[i] << "\n"; print_help(); return 1; }
    }

    // --- Frequency Sweep Mode ---
    if (do_sweep) {
        // Test across 300 MHz, 600 MHz, 900 MHz (typical SDR bands)
        std::vector<float> freqs = {300e6f, 600e6f, 900e6f};
        auto sweep_results = run_frequency_sweep(freqs, theta_true_deg, N, k0, noise, d);
        print_sweep_table(sweep_results);
        if (!csv_file.empty()) {
            save_sweep_csv(sweep_results, csv_file);
        }
        return 0;
    }
    const float pi = 3.14159265358979323846f;
    const float c = 299792458.0f;
    float lambda = c / fcarrier;
    float theta_true_rad = theta_true_deg * pi / 180.0f;
    if (!dphi_override) {
        dphi_true = (2 * pi * d * std::sin(theta_true_rad)) / lambda;
    }
    std::vector<std::complex<float>> ch1, ch2;
    generate_two_channel_tone(N, k0, 1.0f, dphi_true, noise, ch1, ch2);
    GoldenResult res = run_golden(ch1, ch2, fcarrier, d);
    float dphi_err = std::fabs(res.dphi - dphi_true);
    float theta_est_deg = res.theta * 180.0f / pi;
    float theta_err = std::fabs(theta_est_deg - theta_true_deg);
    std::cout << "k0=" << k0
              << ", k_peak=" << res.k_peak
              << ", theta_true(deg)=" << theta_true_deg
              << ", theta_est(deg)=" << theta_est_deg
              << ", abs_error(deg)=" << theta_err
              << ", dphi_true=" << dphi_true
              << ", dphi_est=" << res.dphi
              << ", dphi_error=" << dphi_err
              << std::endl;
    if (dphi_err < 0.05f && theta_err < 1.0f) return 0;
    else return 1;
}
