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
    bool have_lat = false, have_lon = false, have_angle = false, have_file = false;
    double lat = 0.0, lon = 0.0, angle = 0.0;
    std::filesystem::path file_path;
    double radius = 1000.0;   // meters
    long nrays = 4000;        // rays per wavefront

    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--help") {
            print_help(argv[0]);
            return 0;
        }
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

    if (!have_lat || !have_lon || !have_angle || !have_file) {
        std::cerr << "Error: --lat, --lon, --angle, and --file are all required.\n";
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
