// tests/test_plane_waves.cpp
//
// Geometry self-test for plane_waves.{h,cpp} against a real station CSV.
// Usage: test_plane_waves <stations.csv> [radius_m=1000] [nrays=4000] [lat=41.8746] [lon=-87.6301]
#include "plane_waves.h"

#include <cstdio>
#include <cstdlib>

static int g_fail = 0;
#define CHECK(c, ...)                                                      \
    do {                                                                   \
        if (!(c)) {                                                        \
            ++g_fail;                                                      \
            if (g_fail <= 10) { std::printf("FAIL line %d: %s  ", __LINE__, #c); std::printf(__VA_ARGS__); std::printf("\n"); } \
        }                                                                  \
    } while (0)
static bool near(double a, double b, double tol = 1e-9) { return std::fabs(a - b) <= tol; }

int main(int argc, char** argv) {
    if (argc < 2) { std::printf("usage: %s <stations.csv> [radius_m] [nrays] [lat] [lon]\n", argv[0]); return 2; }
    const double R = argc > 2 ? std::atof(argv[2]) : 1000.0;
    const long N = argc > 3 ? std::atol(argv[3]) : 4000;
    const double lat = argc > 4 ? std::atof(argv[4]) : 41.8746;
    const double lon = argc > 5 ? std::atof(argv[5]) : -87.6301;

    const auto loaded = load_fm_stations(argv[1]);
    const auto waves = make_radio_waves(loaded.stations, lat, lon);
    std::printf("%zu stations, R = %.0f m, nrays = %ld\n", waves.size(), R, N);

    const double rho = R / 10.0;                 // test sphere radius
    const double expected = N * 0.01;            // fraction of wavefront area = (rho/R)^2
    const double tol = 0.1 * expected + 2.0;

    for (double el : {0.0, 5.0}) {
        const auto planes = make_plane_waves(waves, R, el);
        CHECK(planes.size() == waves.size(), "size");
        int inside = 0;
        double min_hits = 1e9, max_hits = 0;
        for (std::size_t k = 0; k < planes.size(); ++k) {
            const PlaneWave& p = planes[k];
            const char* cs = waves[k].callsign.c_str();
            inside += p.source_inside_radius;
            CHECK(near(norm(p.to_source), 1) && near(norm(p.e1), 1) && near(norm(p.e2), 1), "%s unit", cs);
            CHECK(near(dot(p.e1, p.e2), 0) && near(dot(p.e1, p.to_source), 0) && near(dot(p.e2, p.to_source), 0), "%s ortho", cs);
            CHECK(near(dot(cross(p.e1, p.e2), p.to_source), 1), "%s handed", cs);
            CHECK(near(norm(p.center), R, 1e-6), "%s center on sphere", cs);
            const double b = std::atan2(p.to_source.x, p.to_source.y) * 180.0 / 3.14159265358979323846;
            CHECK(near(b, waves[k].bearing_deg, 1e-6), "%s bearing %.4f vs %.4f", cs, b, waves[k].bearing_deg);

            const auto rays = generate_rays(p, waves[k], N);
            CHECK(static_cast<long>(rays.size()) == N, "%s ray count", cs);
            double psum = 0.0; int hits = 0;
            for (const Ray& r : rays) {
                psum += r.power_w;
                CHECK(near(dot(r.origin - p.center, p.to_source), 0, 1e-6), "%s in plane", cs);
                CHECK(norm(r.origin - p.center) <= R + 1e-6, "%s in disk", cs);
                const double t = -dot(r.origin, r.direction);
                CHECK(t > 0, "%s heads to rx", cs);
                if (norm(r.origin + t * r.direction) <= rho) ++hits;   // closest approach to receiver
            }
            CHECK(near(psum, waves[k].erp_w, 1e-6 * waves[k].erp_w), "%s power sum %.3f vs %.3f", cs, psum, waves[k].erp_w);
            CHECK(std::fabs(hits - expected) <= tol, "%s hits %d expected %.1f", cs, hits, expected);
            min_hits = std::min<double>(min_hits, hits);
            max_hits = std::max<double>(max_hits, hits);
        }
        std::printf("elevation %.0f deg: %zu planes, %d inside radius, sphere hits min/max = %.0f/%.0f (expected %.0f)\n",
                    el, planes.size(), inside, min_hits, max_hits, expected);
    }
    std::printf(g_fail ? "FAILED (%d checks)\n" : "PASS\n", g_fail);
    return g_fail ? 1 : 0;
}