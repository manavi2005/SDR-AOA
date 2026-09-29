#include "math_utils.h"
#include <cmath>
#include <algorithm>

float wrap_to_pi(float x) {
    const float pi = 3.14159265358979323846f;
    const float two_pi = 2.0f * pi;
    if (x >  pi) x -= two_pi;
    if (x < -pi) x += two_pi;
    return x;
}


float clamp(float x, float lo, float hi) {
    return std::max(lo, std::min(x, hi));
}

float magnitude2(const std::complex<float>& c) {
    return c.real() * c.real() + c.imag() * c.imag();
}

float safe_asin(float x) {
    x = clamp(x, -1.0f, 1.0f);
    return std::asin(x);
}
