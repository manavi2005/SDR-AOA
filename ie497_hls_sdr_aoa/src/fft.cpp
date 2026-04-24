#include "fft.h"
#include <cmath>
#include <algorithm>

static void bit_reverse_reorder(std::vector<std::complex<float>>& x) {
    int N = x.size();
    int j = 0;
    for (int i = 0; i < N; ++i) {
        if (i < j) std::swap(x[i], x[j]);
        int m = N >> 1;
        while (m && (j & m)) {
            j ^= m;
            m >>= 1;
        }
        j ^= m;
    }
}

void fft_inplace(std::vector<std::complex<float>>& x) {
    int N = x.size();
    bit_reverse_reorder(x);
    const float pi = 3.14159265358979323846f;
    for (int s = 1; (1 << s) <= N; ++s) {
        int m = 1 << s;
        float theta = -2.0f * pi / m;
        std::complex<float> wm(std::cos(theta), std::sin(theta));
        for (int k = 0; k < N; k += m) {
            std::complex<float> w(1.0f, 0.0f);
            for (int j = 0; j < m / 2; ++j) {
                std::complex<float> t = w * x[k + j + m / 2];
                std::complex<float> u = x[k + j];
                x[k + j] = u + t;
                x[k + j + m / 2] = u - t;
                w *= wm;
            }
        }
    }
}
