#pragma once
#include <vector>
#include <complex>

struct GoldenResult {
    int k_peak;
    float dphi;
    float theta;
};

GoldenResult run_golden(
    const std::vector<std::complex<float>>& ch1,
    const std::vector<std::complex<float>>& ch2,
    float f_carrier_hz,
    float antenna_spacing_m);
