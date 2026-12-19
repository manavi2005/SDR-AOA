// tests/test_sil_receiver.cpp
//
// Checks the synthesized two-antenna IQ against the README's AoA relation,
// sin(theta) = cos(beta - alpha), measured independently with a cross-spectrum.
// Usage: test_sil_receiver <stations.csv> [lat=41.8746] [lon=-87.6301] [duration_s=0.03]
#include "sil_receiver.h"

#include <cstdio>
#include <cstdlib>

static int g_fail = 0;
#define CHECK(c, ...)                                                      \
    do {                                                                   \
        if (!(c)) {                                                        \
            ++g_fail;                                                      \
            if (g_fail <= 15) { std::printf("FAIL line %d: %s  ", __LINE__, #c); std::printf(__VA_ARGS__); std::printf("\n"); } \
        }                                                                  \
    } while (0)

static const double kPi = 3.14159265358979323846;
static double wrap_pi(double x) { x = std::fmod(x + kPi, 2 * kPi); if (x < 0) x += 2 * kPi; return x - kPi; }

using cd = std::complex<double>;
static void fft(std::vector<cd>& a) {
    const std::size_t n = a.size();
    for (std::size_t i = 1, j = 0; i < n; ++i) {
        std::size_t bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) std::swap(a[i], a[j]);
    }
    for (std::size_t len = 2; len <= n; len <<= 1) {
        const cd wl = std::polar(1.0, -2 * kPi / static_cast<double>(len));
        for (std::size_t i = 0; i < n; i += len) {
            cd w = 1.0;
            for (std::size_t k = 0; k < len / 2; ++k, w *= wl) {
                const cd u = a[i + k], v = a[i + k + len / 2] * w;
                a[i + k] = u + v; a[i + k + len / 2] = u - v;
            }
        }
    }
}

int main(int argc, char** argv) {
    if (argc < 2) { std::printf("usage: %s <stations.csv> [lat] [lon] [duration_s]\n", argv[0]); return 2; }
    const double lat = argc > 2 ? std::atof(argv[2]) : 41.8746;
    const double lon = argc > 3 ? std::atof(argv[3]) : -87.6301;
    const double duration = argc > 4 ? std::atof(argv[4]) : 0.03;

    const auto loaded = load_fm_stations(argv[1]);
    const auto waves = make_radio_waves(loaded.stations, lat, lon);
    const double R = 1000.0; const long N = 4000;
    const auto planes = make_plane_waves(waves, R);

    SilConfig cfg;
    cfg.duration_s = duration;

    std::size_t expect_in_band = 0;
    for (const auto& w : waves)
        if (std::fabs(w.freq_hz - cfg.center_hz) + cfg.band_margin_hz <= 0.5 * cfg.fs_hz) ++expect_in_band;

    const std::size_t seg = 1 << 16;
    for (double alpha : {0.0, 37.5, -120.0}) {
        cfg.baseline_azimuth_deg = alpha;
        const SilResult res = run_sil_receiver(waves, planes, N, cfg);
        CHECK(res.stations.size() == expect_in_band, "synthesized %zu, expected %zu in band", res.stations.size(), expect_in_band);
        CHECK(res.stations.size() + res.dropped.size() == waves.size(), "accounting");
        CHECK(res.rx0.size() == res.rx1.size() && res.rx0.size() >= 2 * seg, "capture too short for the test (use >= 0.011 s)");
        for (const auto& s : res.stations) CHECK(s.n_hit >= 1, "%s no hits", s.callsign.c_str());

        // Averaged Hann-windowed cross-spectrum X1*conj(X0) and auto-spectrum |X0|^2.
        const std::size_t nseg = res.rx0.size() / seg;
        std::vector<cd> cross(seg), auto0(seg);
        for (std::size_t sidx = 0; sidx < nseg; ++sidx) {
            std::vector<cd> X0(seg), X1(seg);
            for (std::size_t n = 0; n < seg; ++n) {
                const double w = 0.5 - 0.5 * std::cos(2 * kPi * static_cast<double>(n) / static_cast<double>(seg));
                X0[n] = w * cd(res.rx0[sidx * seg + n]);
                X1[n] = w * cd(res.rx1[sidx * seg + n]);
            }
            fft(X0); fft(X1);
            for (std::size_t k = 0; k < seg; ++k) { cross[k] += X1[k] * std::conj(X0[k]); auto0[k] += X0[k] * std::conj(X0[k]); }
        }

        double max_err = 0.0, max_theta_err = 0.0, min_pr = 1e300, max_pr = 0.0;
        for (const auto& s : res.stations) {
            const RadioWave& w = waves[s.wave_index];
            const double df = w.freq_hz - cfg.center_hz;
            const long center_bin = std::lround(df / cfg.fs_hz * static_cast<double>(seg));
            const long half = std::lround(60e3 / cfg.fs_hz * static_cast<double>(seg));
            cd csum = 0.0; double psum = 0.0;
            for (long b = -half; b <= half; ++b) {
                const std::size_t k = static_cast<std::size_t>((center_bin + b + static_cast<long>(seg)) % static_cast<long>(seg));
                csum += cross[k]; psum += auto0[k].real();
            }
            const double measured = std::arg(csum);

            // README relation, written independently of the library: sin(theta) = cos(beta - alpha)
            const double ca = std::cos((w.bearing_deg - alpha) * kPi / 180.0);
            const double expected = wrap_pi(2 * kPi * cfg.spacing_m * ca / w.wavelength_m);
            const double err = std::fabs(wrap_pi(measured - expected));
            max_err = std::max(max_err, err);
            CHECK(err < 0.01, "alpha=%.1f %s dphi measured %.4f expected %.4f", alpha, s.callsign.c_str(), measured, expected);
            CHECK(std::fabs(wrap_pi(s.expected_dphi_rad - expected)) < 1e-9, "%s report vs README formula", s.callsign.c_str());

            // theta recovered the way run_golden does it
            const double lambda = w.wavelength_m;
            const double theta_meas = std::asin(measured * lambda / (2 * kPi * cfg.spacing_m)) * 180.0 / kPi;
            const double theta_exp = std::asin(ca) * 180.0 / kPi;
            max_theta_err = std::max(max_theta_err, std::fabs(theta_meas - theta_exp));
            CHECK(std::fabs(s.expected_theta_deg - theta_exp) < 1e-6, "%s theta report", s.callsign.c_str());

            const double pr = psum / w.erp_w;     // received power should track ERP (placeholder amplitude model)
            min_pr = std::min(min_pr, pr); max_pr = std::max(max_pr, pr);
        }
        CHECK(max_pr / min_pr < 1.05, "power/ERP spread %.3f", max_pr / min_pr);
        std::printf("alpha %7.1f deg: %zu stations synthesized, %zu dropped | max dphi err %.5f rad, max theta err %.4f deg, power/ERP spread %.3f | sphere %.1f m, scale %.3g\n",
                    alpha, res.stations.size(), res.dropped.size(), max_err, max_theta_err, max_pr / min_pr, res.sphere_radius_m, res.scale);
    }
    std::printf(g_fail ? "FAILED (%d checks)\n" : "PASS\n", g_fail);
    return g_fail ? 1 : 0;
}