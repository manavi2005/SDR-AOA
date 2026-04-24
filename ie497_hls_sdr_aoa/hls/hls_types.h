#pragma once
#include <cmath>

struct cfloat {
    float re, im;
    cfloat() : re(0), im(0) {}
    cfloat(float r, float i) : re(r), im(i) {}
};

inline cfloat cadd(const cfloat& a, const cfloat& b) {
    return cfloat(a.re + b.re, a.im + b.im);
}
inline cfloat cmul(const cfloat& a, const cfloat& b) {
    return cfloat(a.re * b.re - a.im * b.im, a.re * b.im + a.im * b.re);
}
inline float magnitude2(const cfloat& c) {
    return c.re * c.re + c.im * c.im;
}
inline float catan2(const cfloat& c) {
    return atan2f(c.im, c.re);
}
