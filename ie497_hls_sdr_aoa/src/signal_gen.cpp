#include "signal_gen.h"
#include <cmath>
#include <random>

void generate_two_channel_tone(
    int N,
    int k0,
    float amp,
    float dphi_true,
    float noise_std,
    std::vector<std::complex<float>>& ch1,
    std::vector<std::complex<float>>& ch2)
{
    ch1.resize(N);
    ch2.resize(N);
    std::mt19937 rng(42);
    std::normal_distribution<float> dist(0.0f, noise_std);
    const float pi = 3.14159265358979323846f;
    for (int n = 0; n < N; ++n) {
        float phase = 2 * pi * k0 * n / N;
        float re = amp * std::cos(phase);
        float im = amp * std::sin(phase);
        if (noise_std > 0) {
            re += dist(rng);
            im += dist(rng);
        }
        ch1[n] = std::complex<float>(re, im);
        // ch2 is ch1 rotated by dphi_true
        float re2 = re * std::cos(dphi_true) - im * std::sin(dphi_true);
        float im2 = re * std::sin(dphi_true) + im * std::cos(dphi_true);
        ch2[n] = std::complex<float>(re2, im2);
    }
}
