#include "golden.h"
#include "fft.h"
#include "math_utils.h"
#include <cmath>

GoldenResult run_golden(
    const std::vector<std::complex<float>>& ch1_in,
    const std::vector<std::complex<float>>& ch2_in,
    float f_carrier_hz,
    float antenna_spacing_m)
{
    int N = ch1_in.size();
    std::vector<std::complex<float>> X1 = ch1_in;
    std::vector<std::complex<float>> X2 = ch2_in;
    fft_inplace(X1);
    fft_inplace(X2);
    // Peak detect (ignore DC and Nyquist)
    int k_peak = 1;
    float max_mag = 0.0f;
    for (int k = 1; k < N/2; ++k) {
        float mag = magnitude2(X1[k]);
        if (mag > max_mag) {
            max_mag = mag;
            k_peak = k;
        }
    }
    // Phase diff
    float phi1 = std::atan2(X1[k_peak].imag(), X1[k_peak].real());
    float phi2 = std::atan2(X2[k_peak].imag(), X2[k_peak].real());
    float dphi = wrap_to_pi(phi2 - phi1);
    // AoA
    const float c = 299792458.0f;
    float lambda = c / f_carrier_hz;
    float arg = (dphi * lambda) / (2 * 3.14159265358979323846f * antenna_spacing_m);
    float theta = safe_asin(arg);
    GoldenResult res;
    res.k_peak = k_peak;
    res.dphi = dphi;
    res.theta = theta;
    return res;
}
