#include "aoa_top.h"
#include "hls_types.h"
#include <vector>
#include <complex>
#include <cmath>
#include <iostream>
#include <cstdlib>

// Minimal signal generator (matches src/signal_gen)
void generate_two_channel_tone(
    int N, int k0, float amp, float dphi_true, float noise_std,
    std::vector<std::complex<float>>& ch1,
    std::vector<std::complex<float>>& ch2)
{
    ch1.resize(N);
    ch2.resize(N);
    unsigned int seed = 42;
    for (int n = 0; n < N; ++n) {
        float phase = 2 * 3.14159265358979323846f * k0 * n / N;
        float re = amp * std::cos(phase);
        float im = amp * std::sin(phase);
        if (noise_std > 0) {
            // Simple LCG noise
            seed = seed * 1664525 + 1013904223;
            float noise = ((seed >> 8) & 0xFFFF) / 65536.0f * 2 - 1;
            re += noise * noise_std;
            seed = seed * 1664525 + 1013904223;
            noise = ((seed >> 8) & 0xFFFF) / 65536.0f * 2 - 1;
            im += noise * noise_std;
        }
        ch1[n] = std::complex<float>(re, im);
        float re2 = re * std::cos(dphi_true) - im * std::sin(dphi_true);
        float im2 = re * std::sin(dphi_true) + im * std::cos(dphi_true);
        ch2[n] = std::complex<float>(re2, im2);
    }
}

// Golden reference (matches src/golden)
struct GoldenResult {
    int k_peak;
    float dphi;
    float theta;
};
GoldenResult run_golden(
    const std::vector<std::complex<float>>& ch1,
    const std::vector<std::complex<float>>& ch2)
{
    int N = ch1.size();
    std::vector<std::complex<float>> X1 = ch1;
    std::vector<std::complex<float>> X2 = ch2;
    // FFT (copy from src/fft.cpp)
    auto bit_reverse_reorder = [](std::vector<std::complex<float>>& x) {
        int N = x.size(); int j = 0;
        for (int i = 0; i < N; ++i) {
            if (i < j) std::swap(x[i], x[j]);
            int m = N >> 1;
            while (m && (j & m)) { j ^= m; m >>= 1; }
            j ^= m;
        }
    };
    auto fft_inplace = [&](std::vector<std::complex<float>>& x) {
        int N = x.size();
        bit_reverse_reorder(x);
        const float pi = 3.14159265358979323846f;
        for (int s = 1; (1 << s) <= N; ++s) {
            int m = 1 << s;
            std::complex<float> wm(std::cos(-2 * pi / m), std::sin(-2 * pi / m));
            for (int k = 0; k < N; k += m) {
                std::complex<float> w(1, 0);
                for (int j = 0; j < m / 2; ++j) {
                    std::complex<float> t = w * x[k + j + m / 2];
                    std::complex<float> u = x[k + j];
                    x[k + j] = u + t;
                    x[k + j + m / 2] = u - t;
                    w *= wm;
                }
            }
        }
    };
    fft_inplace(X1);
    fft_inplace(X2);
    int k_peak = 1;
    float max_mag = 0.0f;
    for (int k = 1; k < N/2; ++k) {
        float mag = std::norm(X1[k]);
        if (mag > max_mag) { max_mag = mag; k_peak = k; }
    }
    float phi1 = std::atan2(X1[k_peak].imag(), X1[k_peak].real());
    float phi2 = std::atan2(X2[k_peak].imag(), X2[k_peak].real());
    float dphi = phi2 - phi1;
    // wrap to [-pi, pi]
    const float pi = 3.14159265358979323846f;
    dphi = std::fmod(dphi + pi, 2 * pi);
    if (dphi < 0) dphi += 2 * pi;
    dphi -= pi;
    // AoA
    const float c = 299792458.0f;
    const float f_carrier = 1e8f;
    const float d = 0.2f;
    float lambda = c / f_carrier;
    float arg = (dphi * lambda) / (2 * pi * d);
    if (arg < -1.0f) arg = -1.0f;
    if (arg > 1.0f) arg = 1.0f;
    float theta = std::asin(arg);
    GoldenResult res;
    res.k_peak = k_peak;
    res.dphi = dphi;
    res.theta = theta;
    return res;
}

int main() {
    const int N = 1024;
    const int k0 = 64;
    const float dphi_true = 0.6f;
    const float noise = 0.01f;
    std::vector<std::complex<float>> ch1, ch2;
    generate_two_channel_tone(N, k0, 1.0f, dphi_true, noise, ch1, ch2);
    GoldenResult gold = run_golden(ch1, ch2);
    // Convert to cfloat arrays
    cfloat ch1_hls[N], ch2_hls[N];
    for (int i = 0; i < N; ++i) {
        ch1_hls[i].re = ch1[i].real();
        ch1_hls[i].im = ch1[i].imag();
        ch2_hls[i].re = ch2[i].real();
        ch2_hls[i].im = ch2[i].imag();
    }
    int k_peak_hls = 0;
    float dphi_hls = 0, theta_hls = 0;
    aoa_top(ch1_hls, ch2_hls, &k_peak_hls, &dphi_hls, &theta_hls);
    // Compare
    bool pass = true;
    if (!(std::abs(k_peak_hls - gold.k_peak) <= 1)) {
        std::cout << "FAIL: k_peak mismatch: gold=" << gold.k_peak << ", hls=" << k_peak_hls << std::endl;
        pass = false;
    }
    if (std::abs(dphi_hls - gold.dphi) > 1e-3f) {
        std::cout << "FAIL: dphi mismatch: gold=" << gold.dphi << ", hls=" << dphi_hls << std::endl;
        pass = false;
    }
    if (std::abs(theta_hls - gold.theta) > 1e-4f) {
        std::cout << "FAIL: theta mismatch: gold=" << gold.theta << ", hls=" << theta_hls << std::endl;
        pass = false;
    }
    if (pass) {
        std::cout << "PASS" << std::endl;
        return 0;
    } else {
        return 1;
    }
}
