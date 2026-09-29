#pragma once
#include "hls_types.h"
#include <ap_axi_sdata.h>
#include <hls_stream.h>

// Use small non-zero USER/ID/DEST widths so fields exist and are usable
typedef ap_axiu<64, 1, 1, 1> axis_cfloat_t;

void aoa_top(
    hls::stream<axis_cfloat_t>& ch1_in,
    hls::stream<axis_cfloat_t>& ch2_in,
    int* k_peak_out,
    float* dphi_out,
    float* theta_out,
    float f_carrier,
    float d);

void fft_inplace(cfloat x[1024]);
float wrap_to_pi(float x);
float safe_asin(float x);
