#pragma once
#include "hls_types.h"

void aoa_top(
    const cfloat ch1_in[1024],
    const cfloat ch2_in[1024],
    int* k_peak_out,
    float* dphi_out,
    float* theta_out);
