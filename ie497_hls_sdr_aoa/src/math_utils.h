#pragma once
#include <complex>

float wrap_to_pi(float x);
float clamp(float x, float lo, float hi);
float magnitude2(const std::complex<float>& c);
float safe_asin(float x);
