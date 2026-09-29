#include "aoa_top.h"
#include "hls_types.h"
#include <vector>
#include <complex>
#include <cmath>
#include <iostream>
#include <cstdlib>
#include <cassert>
#include <cstring>
#include <ap_axi_sdata.h>
#include <hls_stream.h>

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
    const std::vector<std::complex<float>>& ch2,
    float f_carrier,
    float d)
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
    float lambda = c / f_carrier;
    float arg = (dphi * lambda) / (2 * pi * d);
    float theta = std::asin(arg);
    return {k_peak, dphi, theta};
}

static axis_cfloat_t pack_axis(float re, float im, bool is_last) {
    unsigned int re_u, im_u;
    std::memcpy(&re_u, &re, sizeof(float));
    std::memcpy(&im_u, &im, sizeof(float));
    axis_cfloat_t w;
    w.data.range(31, 0)  = re_u;
    w.data.range(63, 32) = im_u;
    w.keep = -1;
    w.strb = -1;
    w.last = is_last ? 1 : 0;
    w.user = 0;
    w.id   = 0;
    w.dest = 0;
    return w;
}

int main() {
    const int N = 1024;
    const int k0 = 100;
    const float amp = 1.0f;
    const float dphi_true = 0.1f;
    const float noise_std = 0.01f;
    const float f_carrier = 1e8f;
    const float d = 0.2f;

    std::vector<std::complex<float>> ch1, ch2;
    generate_two_channel_tone(N, k0, amp, dphi_true, noise_std, ch1, ch2);

    GoldenResult golden = run_golden(ch1, ch2, f_carrier, d);
    std::cout << "Golden: k_peak=" << golden.k_peak
              << ", dphi=" << golden.dphi
              << ", theta=" << golden.theta << "\n";

    hls::stream<axis_cfloat_t> ch1_stream;
	hls::stream<axis_cfloat_t> ch2_stream;
	for (int i = 0; i < 1024; ++i) {
		bool last = (i == 1023);
		ch1_stream.write(pack_axis(ch1[i].real(), ch1[i].imag(), last));
		ch2_stream.write(pack_axis(ch2[i].real(), ch2[i].imag(), last));
	}

    int k_peak;
    float dphi, theta;
    aoa_top(ch1_stream, ch2_stream, &k_peak, &dphi, &theta, f_carrier, d);
    std::cout << "HLS: k_peak=" << k_peak
              << ", dphi=" << dphi
              << ", theta=" << theta << "\n";

    // Compare results
    const float tol = 1e-3f;
    bool pass = std::abs(k_peak - golden.k_peak) < 1 &&
                std::abs(dphi - golden.dphi) < tol &&
                std::abs(theta - golden.theta) < tol;
    if (pass) {
        std::cout << "PASS\n";
    } else {
        std::cout << "FAIL\n";
    }

    return 0;
}
