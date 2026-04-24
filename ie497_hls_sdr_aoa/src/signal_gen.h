#pragma once
#include <vector>
#include <complex>

void generate_two_channel_tone(
    int N,
    int k0,
    float amp,
    float dphi_true,
    float noise_std,
    std::vector<std::complex<float>>& ch1,
    std::vector<std::complex<float>>& ch2);
