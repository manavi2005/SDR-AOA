#pragma once
#include <vector>
#include <complex>
#include "hls_types.h"

void fft_inplace(std::vector<std::complex<float>>& x);
void fft_inplace(cfloat x[1024]);
