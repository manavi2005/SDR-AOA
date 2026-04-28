#pragma once
#include "hls_types.h"

void aoa_top(
    const cfloat ch1_in[1024],
    const cfloat ch2_in[1024],
    int* k_peak_out,
    float* dphi_out,
    float* theta_out,
    float f_carrier,
    float d);

// Added declarations for missing functions
void fft_inplace(cfloat x[1024]);
float wrap_to_pi(float x);
float safe_asin(float x);
