#include "math_utils.h"
#include <cmath>

float wrap_to_pi(float x) {
    const float pi = 3.14159265358979323846f;
    x = std::fmod(x + pi, 2 * pi);
    if (x < 0) x += 2 * pi;
    return x - pi;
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
