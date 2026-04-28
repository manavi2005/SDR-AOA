#include "aoa_top.h"
#include <cmath>

// Uncommented and refined HLS pragmas for AXI and AXI-lite interfaces
#pragma HLS INTERFACE s_axilite port=return bundle=CTRL
#pragma HLS INTERFACE m_axi depth=1024 port=ch1_in offset=slave
#pragma HLS INTERFACE m_axi depth=1024 port=ch2_in offset=slave
#pragma HLS INTERFACE s_axilite port=k_peak_out bundle=CTRL
#pragma HLS INTERFACE s_axilite port=dphi_out bundle=CTRL
#pragma HLS INTERFACE s_axilite port=theta_out bundle=CTRL
#pragma HLS INTERFACE s_axilite port=f_carrier bundle=CTRL
#pragma HLS INTERFACE s_axilite port=d bundle=CTRL

// Added pipeline pragma for loop pipelining
#pragma HLS PIPELINE
void aoa_top(
    const cfloat ch1_in[1024],
    const cfloat ch2_in[1024],
    int* k_peak_out,
    float* dphi_out,
    float* theta_out,
    float f_carrier,
    float d)
{
    cfloat X1[1024], X2[1024];
    for (int i = 0; i < 1024; ++i) {
        X1[i] = ch1_in[i];
        X2[i] = ch2_in[i];
    }
    fft_inplace(X1);
    fft_inplace(X2);
    // Peak detect (ignore DC and Nyquist)
    int k_peak = 1;
    float max_mag = 0.0f;
    for (int k = 1; k < 1024/2; ++k) {
        float mag = magnitude2(X1[k]);
        if (mag > max_mag) {
            max_mag = mag;
            k_peak = k;
        }
    }
    float phi1 = atan2f(X1[k_peak].im, X1[k_peak].re);
    float phi2 = atan2f(X2[k_peak].im, X2[k_peak].re);
    float dphi = wrap_to_pi(phi2 - phi1);

    // AoA
    const float c = 299792458.0f;
    float lambda = c / f_carrier;
    float arg = (dphi * lambda) / (2 * 3.14159265358979323846f * d);
    float theta = safe_asin(arg);
    *k_peak_out = k_peak;
    *dphi_out = dphi;
    *theta_out = theta;
}
