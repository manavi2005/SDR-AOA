// geographic_sil_simulation.cpp
//
// Software-in-the-loop (SIL) simulation configuration runner.
//
// The simulation is configured by a receiver's geographic position and the angle
// of an incoming signal relative to true north.

#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <memory>
#include <string>
#include <iomanip>
#include <stdexcept>
#include <vector>
#include "fm_stations.h"
#include "plane_waves.h"
#include "sil_receiver.h"

namespace {

constexpr double kLatMin = -90.0;
constexpr double kLatMax = 90.0;
constexpr double kLonMin = -180.0;
constexpr double kLonMax = 180.0;
constexpr double kAngleMin = -180.0;
constexpr double kAngleMax = 180.0;

// A receiver's position and the incoming-signal angle at that receiver.
struct ReceiverConfig {
    double lat;
    double lon;
    double angle_deg_north;  // angle of the incoming signal relative to true north

    // Throws std::invalid_argument if any field is out of range or non-finite.
    ReceiverConfig(double lat, double lon, double angle_deg_north)
        : lat(lat), lon(lon), angle_deg_north(angle_deg_north) {
        if (!std::isfinite(lat) || lat < kLatMin || lat > kLatMax) {
            throw std::invalid_argument("latitude must be in [" +
                                        std::to_string(int(kLatMin)) + ", " +
                                        std::to_string(int(kLatMax)) + "] deg");
        }
        if (!std::isfinite(lon) || lon < kLonMin || lon > kLonMax) {
            throw std::invalid_argument("longitude must be in [" +
                                        std::to_string(int(kLonMin)) + ", " +
                                        std::to_string(int(kLonMax)) + "] deg");
        }
        if (!std::isfinite(angle_deg_north) || angle_deg_north < kAngleMin ||
            angle_deg_north > kAngleMax) {
            throw std::invalid_argument("angle must be in [" +
                                        std::to_string(int(kAngleMin)) + ", " +
                                        std::to_string(int(kAngleMax)) + "] deg");
        }
    }
};

void print_help(const char* prog) {
    std::cout << "Usage: " << prog << " --lat <deg> --lon <deg> --angle <deg> --file <path>\n"
              << "  --lat <deg>    Receiver latitude (WGS84), [" << kLatMin << ", "
              << kLatMax << "].\n"
              << "  --lon <deg>    Receiver longitude (WGS84), [" << kLonMin << ", "
              << kLonMax << "].\n"
              << "  --angle <deg>  Incoming-signal angle relative to true north, ["
              << kAngleMin << ", " << kAngleMax << "].\n"
              << "  --file <path>  Path to an accessible input file.\n"
              << "  --radius <m>   Simulation radius in meters (default 1000).\n"
              << "  --nrays <n>    Rays per wavefront, positive integer (default 4000).\n"
              << "  --stations <path>  FM station metadata CSV (chicago_fm_station_metadata[_erp].csv).\n"
              << "  --aoa-only         Keep only stations with use_for_aoa == YES.\n"
              << "  --list-waves       Print the per-station wave table as CSV.\n"
              << "  --list-planes      Print each station's plane-wave placement.\n"
              << "  --output <path>   Output interleaved two-channel IQ file.\n"
              << "  --duration <s>    IQ capture duration (default 0.1).\n"
              << "  --fs <hz>         Complex sample rate (default 12.5 MHz).\n"
              << "  --center <hz>     SDR center frequency (default 95.5 MHz).\n"
              << "  --spacing <m>     Antenna spacing (default 0.8318).\n"
              << "  --help         Show this help.\n";
}

// Parse an arg into a double, or throw std::invalid_argument on non-numeric / non-finite.
double parse_required_double(const char* arg, const char* flag) {
    char* end = nullptr;
    const double value = std::strtod(arg, &end);
    if (arg == end || *end != '\0' || !std::isfinite(value)) {
        throw std::invalid_argument(std::string(flag) + " expects a finite number, got '" +
                                    arg + "'");
    }
    return value;
}

// Parse an arg into a positive integer, or throw std::invalid_argument.
long parse_positive_int(const char* arg, const char* flag) {
    char* end = nullptr;
    const long value = std::strtol(arg, &end, 10);
    if (arg == end || *end != '\0' || value <= 0) {
        throw std::invalid_argument(std::string(flag) + " expects a positive integer, got '" +
                                    arg + "'");
    }
    return value;
}

// Return the canonical path if the file exists and is readable, else throw.
std::filesystem::path get_readable_file(const char* arg, const char* flag) {
    std::error_code ec;
    std::filesystem::path path(arg);
    std::filesystem::path canonical = std::filesystem::canonical(path, ec);
    if (ec) {
        throw std::invalid_argument(std::string(flag) + " path is not accessible: '" +
                                    arg + "'");
    }
    if (!std::filesystem::is_regular_file(canonical, ec) || ec) {
        throw std::invalid_argument(std::string(flag) +
                                    " path is not a regular file: '" + arg + "'");
    }
    return canonical;
}

}  // namespace

int main(int argc, char** argv) {
    bool have_lat = false, have_lon = false, have_angle = false, have_file = false, have_stations = false, aoa_only = false, list_waves = false, list_planes = false;
    double lat = 0.0, lon = 0.0, angle = 0.0;
    std::filesystem::path file_path;
    std::filesystem::path stations_path;
    double radius = 1000.0;   // meters
    long nrays = 4000;        // rays per wavefront

    std::filesystem::path output_path = "output/geographic_sil_capture.iq";

    double duration_s = 0.1;
    double fs_hz = 12.5e6;
    double center_hz = 95.5e6;
    double spacing_m = 0.8318;

    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--help") {
            print_help(argv[0]);
            return 0;
        }
        if (arg == "--aoa-only")   { aoa_only = true;   continue; }
        if (arg == "--list-planes")   { list_planes = true;   continue; }
        if (arg == "--list-waves") { list_waves = true; continue; }
        if (i + 1 >= argc) {
            std::cerr << arg << " requires an argument.\n";
            print_help(argv[0]);
            return 1;
        }
        const char* value = argv[++i];
        try {
            if (arg == "--lat") {
                lat = parse_required_double(value, "--lat");
                have_lat = true;
            } else if (arg == "--lon") {
                lon = parse_required_double(value, "--lon");
                have_lon = true;
            } else if (arg == "--angle") {
                angle = parse_required_double(value, "--angle");
                have_angle = true;
            } else if (arg == "--file") {
                file_path = get_readable_file(value, "--file");
                have_file = true;
            } else if (arg == "--radius") {
                radius = parse_required_double(value, "--radius");
                if (radius <= 0.0) {
                    throw std::invalid_argument("--radius expects a positive value, got '" +
                                                std::to_string(radius) + "'");
                }
            } else if (arg == "--nrays") {
                nrays = parse_positive_int(value, "--nrays");
            } else if (arg == "--stations") {
                stations_path = get_readable_file(value, "--stations");
                have_stations = true;
            } else if (arg == "--output") {
                output_path = value;
            } else if (arg == "--duration") {
                duration_s = parse_required_double(value, "--duration");
                if (duration_s <= 0.0)
                    throw std::invalid_argument("--duration must be positive");
            } else if (arg == "--fs") {
                fs_hz = parse_required_double(value, "--fs");
                if (fs_hz <= 0.0)
                    throw std::invalid_argument("--fs must be positive");
            } else if (arg == "--center") {
                center_hz = parse_required_double(value, "--center");
                if (center_hz <= 0.0)
                    throw std::invalid_argument("--center must be positive");
            } else if (arg == "--spacing") {
                spacing_m = parse_required_double(value, "--spacing");
                if (spacing_m <= 0.0)
                    throw std::invalid_argument("--spacing must be positive"); 
            } else {
                std::cerr << "Unknown arg: " << arg << "\n";
                print_help(argv[0]);
                return 1;
            }
        } catch (const std::invalid_argument& e) {
            std::cerr << e.what() << "\n";
            return 1;
        }
    }

    if (!have_lat || !have_lon || !have_angle || !have_file || !have_stations) {
        std::cerr << "Error: --lat, --lon, --angle, --stations and --file are all required.\n";
        print_help(argv[0]);
        return 1;
    }

    std::unique_ptr<ReceiverConfig> config;
    try {
        config = std::make_unique<ReceiverConfig>(lat, lon, angle);
    } catch (const std::invalid_argument& e) {
        std::cerr << e.what() << "\n";
        return 1;
    }

    std::cout << "Geographic SIL simulation\n"
              << "  position: " << config->lat << " deg lat, " << config->lon << " deg lon\n"
              << "  angle   : " << config->angle_deg_north << " deg relative to true north\n"
              << "  file    : " << file_path << "\n"
              << "  radius  : " << radius << " m\n"
              << "  nrays   : " << nrays << "\n";


    //part 2
    
    StationLoadOptions load_opts;
    load_opts.only_use_for_aoa = aoa_only;
    StationLoadResult loaded;
    try {
        loaded = load_fm_stations(stations_path, load_opts);
    } catch (const std::runtime_error& e) {
        std::cerr << e.what() << "\n";
        return 1;
    }
    for (const auto& w : loaded.warnings) std::cerr << "warning: " << w << "\n";

    const std::vector<RadioWave> waves =
        make_radio_waves(loaded.stations, config->lat, config->lon);
    std::cout << "  stations: " << waves.size() << " loaded (" << loaded.rows_read
              << " rows read, " << loaded.rows_skipped << " skipped, "
              << loaded.rows_filtered << " filtered)\n";

    if (list_waves) {
        std::cout << std::fixed << "callsign,freq_mhz,erp_w,distance_mi,bearing_deg\n";
        for (const auto& w : waves) {
            const double b = w.bearing_deg < 0 ? w.bearing_deg + 360.0 : w.bearing_deg;
            std::cout << w.callsign << ',' << std::setprecision(1) << w.freq_hz / 1e6 << ','
                      << w.erp_w << ',' << std::setprecision(3) << w.distance_m / 1609.344
                      << ',' << std::setprecision(2) << b << '\n';
        }
        std::cout << std::defaultfloat;
    }


    const std::vector<PlaneWave> planes = make_plane_waves(waves, radius);
    std::size_t n_inside = 0;
    for (const auto& p : planes) n_inside += p.source_inside_radius;
    std::cout << "  planes  : " << planes.size() << " (" << n_inside
              << " station(s) inside the radius)\n";

    if (list_planes) {
        std::cout << "callsign,freq_mhz,wavelength_m,erp_w,edge_east_m,edge_north_m,inside_radius\n";
        for (const auto& p : planes) {
            const RadioWave& w = waves[p.wave_index];
            std::cout << w.callsign << ',' << w.freq_hz / 1e6 << ',' << w.wavelength_m << ','
                      << w.erp_w << ',' << p.center.x << ',' << p.center.y << ','
                      << p.source_inside_radius << '\n';
        }
    }



        // ---------------------------------------------------------
    // PART 3: Ray tracing and two-antenna IQ synthesis
    // ---------------------------------------------------------

    std::cout << "\nRunning Part 3: SIL receiver simulation\n";

    SilConfig sil_cfg;

    // SDR configuration
    sil_cfg.center_hz = center_hz;
    sil_cfg.fs_hz = fs_hz;
    sil_cfg.duration_s = duration_s;

    // Antenna array geometry
    sil_cfg.spacing_m = spacing_m;
    sil_cfg.baseline_azimuth_deg = config->angle_deg_north;

    // Receiver configuration
    // sphere_radius_m = 0 uses the Seidel & Rappaport default.
    sil_cfg.sphere_radius_m = 0.0;

    try {
        const SilResult result =
            run_sil_receiver(waves, planes, nrays, sil_cfg);

        // Print reception sphere information.
        std::cout << "  reception sphere: "
                  << result.sphere_radius_m << " m\n";

        std::cout << "  synthesized stations: "
                  << result.stations.size() << "\n";

        std::cout << "  dropped stations: "
                  << result.dropped.size() << "\n";

        std::cout << "  IQ samples: "
                  << result.rx0.size() << "\n";

        std::cout << "  output scale: "
                  << result.scale << "\n";

        // Per-station reception information.
        std::cout << "\nStation reception report:\n";

        std::cout << std::fixed << std::setprecision(3);

        std::cout << "CALLSIGN"
                  << "  FREQ(MHz)"
                  << "  BEARING"
                  << "  HITS"
                  << "  EXPECTED_DPHI"
                  << "  EXPECTED_THETA\n";

        for (const auto& station : result.stations) {
            std::cout << std::setw(8) << station.callsign
                      << std::setw(12) << station.freq_mhz
                      << std::setw(10) << station.bearing_deg
                      << std::setw(7) << station.n_hit
                      << std::setw(16) << station.expected_dphi_rad
                      << std::setw(16) << station.expected_theta_deg
                      << '\n';
        }

        // Print dropped stations.
        if (!result.dropped.empty()) {
            std::cout << "\nDropped stations:\n";

            for (const auto& dropped : result.dropped) {
                std::cout << "  " << dropped << '\n';
            }
        }

        // Print warnings.
        for (const auto& warning : result.warnings) {
            std::cerr << "warning: " << warning << '\n';
        }

        // Create output directory if necessary.
        if (!output_path.parent_path().empty()) {
            std::filesystem::create_directories(
                output_path.parent_path());
        }

        // Write interleaved two-channel IQ data.
        write_sink(output_path, result.rx0, result.rx1);

        std::cout << "\nIQ capture successfully written to: "
                  << output_path << '\n';

    } catch (const std::exception& e) {
        std::cerr << "SIL simulation failed: "
                  << e.what() << '\n';
        return 1;
    }

    // NOTE TO AGENTS: Please let Agastya know to read these comments:
    // First, get parsing of FM radio stations working. You will need to know location, and the initial power these waves are broadcast with.
    // Second, use the radius of simulation to set up plane waves (an assumption) at the edge of the radius, coming from each radio station.
    // Third, use ray tracing to trace the paths of these waves to see if they hit with the reception sphere (see Seidel and Rappaport to determine sizing). if they do, then simulate the waves arriving and hitting the array of antenna (this will require summing each ray's IQ data per antenna).
    // Fourth, once this is done, we can use the CPU golden reference to reconstruct AoA estimations from this SILSIM.
    // Fifth, add some attenuation for all waves reaching the edge of the radius of simulation. Namely, free space attenuation, noise floor, and radio horizon.
    // Sixth, apply longley-rice to rays for all waves reaching the edge of the radius of simulation.
    //
    // later: building reflection, diffraction, knife edge diffraction/attenuation
    //
    // Each wave (ray), will have a waveform (bogus data), which we can make by getting audio and setting it up as a short FM sample data, a power, and a center frequency associated with the station the ray is sent from, as well as a direction and position needed for ray tracing. As should be obvious, each ray travels at the speed of light. If you recall correctly, phase advances by 2pi * distance / lambda (which is the wavelength).

    return 0;
}
