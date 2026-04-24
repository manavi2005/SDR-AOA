#include "fft.h"
#include <cmath>
#include <algorithm>

// Added overload for cfloat arrays
#include "hls_types.h"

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

// Added overload for cfloat arrays
void fft_inplace(cfloat x[1024]) {
    int N = 1024;
    // Bit-reverse reorder
    int j = 0;
    for (int i = 0; i < N; ++i) {
        if (i < j) {
            cfloat tmp = x[i];
            x[i] = x[j];
            x[j] = tmp;
        }
        int m = N >> 1;
        while (m && (j & m)) {
            j ^= m;
            m >>= 1;
        }
        j ^= m;
    }
    // FFT computation
    const float pi = 3.14159265358979323846f;
    for (int s = 1; (1 << s) <= N; ++s) {
        int m = 1 << s;
        float theta = -2.0f * pi / m;
        float wmr = cosf(theta);
        float wmi = sinf(theta);
        for (int k = 0; k < N; k += m) {
            float wr = 1.0f, wi = 0.0f;
            for (int j = 0; j < m / 2; ++j) {
                int t_idx = k + j + m / 2;
                int u_idx = k + j;
                float tr = wr * x[t_idx].re - wi * x[t_idx].im;
                float ti = wr * x[t_idx].im + wi * x[t_idx].re;
                float ur = x[u_idx].re;
                float ui = x[u_idx].im;
                x[u_idx].re = ur + tr;
                x[u_idx].im = ui + ti;
                x[t_idx].re = ur - tr;
                x[t_idx].im = ui - ti;
                float wr_next = wr * wmr - wi * wmi;
                wi = wr * wmi + wi * wmr;
                wr = wr_next;
            }
        }
    }
}
