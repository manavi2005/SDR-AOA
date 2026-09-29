#include "aoa_top.h"
#include <cmath>
#include <ap_int.h>
#include <cstring>

// Top-level HLS interfaces: AXI-Stream for input channels, AXI-Lite for control

void aoa_top(
    hls::stream<axis_cfloat_t>& ch1_in,
    hls::stream<axis_cfloat_t>& ch2_in,
    int* k_peak_out,
    float* dphi_out,
    float* theta_out,
    float f_carrier,
    float d)
{
#pragma HLS INTERFACE axis port=ch1_in
#pragma HLS INTERFACE axis port=ch2_in
#pragma HLS INTERFACE s_axilite port=k_peak_out bundle=CTRL
#pragma HLS INTERFACE s_axilite port=dphi_out bundle=CTRL
#pragma HLS INTERFACE s_axilite port=theta_out bundle=CTRL
#pragma HLS INTERFACE s_axilite port=f_carrier bundle=CTRL
#pragma HLS INTERFACE s_axilite port=d bundle=CTRL
#pragma HLS INTERFACE s_axilite port=return bundle=CTRL

    // Read streams and unpack into internal arrays
    cfloat X1[1024], X2[1024];
    for (int i = 0; i < 1024; ++i) {
#pragma HLS PIPELINE II=1
        axis_cfloat_t a1 = ch1_in.read();
        axis_cfloat_t a2 = ch2_in.read();
        // Extract lower 32 bits -> re, upper 32 bits -> im
        unsigned int re_u1 = (unsigned int) a1.data.range(31, 0);
        unsigned int im_u1 = (unsigned int) a1.data.range(63, 32);
        unsigned int re_u2 = (unsigned int) a2.data.range(31, 0);
        unsigned int im_u2 = (unsigned int) a2.data.range(63, 32);
        float re1, im1, re2, im2;
        std::memcpy(&re1, &re_u1, sizeof(float));
        std::memcpy(&im1, &im_u1, sizeof(float));
        std::memcpy(&re2, &re_u2, sizeof(float));
        std::memcpy(&im2, &im_u2, sizeof(float));
        X1[i].re = re1; X1[i].im = im1;
        X2[i].re = re2; X2[i].im = im2;
    }

    // Use existing FFT and processing functions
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
