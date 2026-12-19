// fm_stations.h
//
// FM station CSV parsing and RadioWave setup for the geographic SIL simulation.
#pragma once

#include <cstddef>
#include <filesystem>
#include <string>
#include <vector>

constexpr double kSpeedOfLight = 299792458.0;  // m/s

// One row of chicago_fm_station_metadata[_erp].csv (only the fields the sim needs).
struct FmStation {
    double freq_mhz = 0.0;
    std::string callsign;
    std::string station_name;
    std::string city;
    double lat = 0.0;      // deg, WGS84
    double lon = 0.0;      // deg, WGS84
    double erp_kw = 0.0;   // effective radiated power, kW
    double haat_m = 0.0;   // height above average terrain (m); 0 if missing (needed for Longley-Rice later)
    bool use_for_aoa = false;
    std::string fcc_class;
    std::string fcc_status;
    long facility_id = 0;
};

struct StationLoadOptions {
    bool only_use_for_aoa = false;  // keep only rows with use_for_aoa == YES
};

struct StationLoadResult {
    std::vector<FmStation> stations;
    std::size_t rows_read = 0;
    std::size_t rows_skipped = 0;          // malformed / missing required data
    std::size_t rows_filtered = 0;         // dropped by options (e.g. use_for_aoa == NO)
    std::vector<std::string> warnings;     // one per skipped row
};

// Throws std::runtime_error if the file can't be opened or required columns are missing.
StationLoadResult load_fm_stations(const std::filesystem::path& csv_path,
                                   const StationLoadOptions& opts = {});

// A transmitting source as seen from the receiver. Waveform, plane-wave
// placement, and attenuation get added here in later steps.
struct RadioWave {
    std::string callsign;
    double freq_hz = 0.0;        // center frequency
    double wavelength_m = 0.0;   // c / f
    double erp_w = 0.0;          // initial broadcast power (ERP, watts)
    double tx_lat = 0.0;
    double tx_lon = 0.0;
    double haat_m = 0.0;
    double distance_m = 0.0;     // great-circle distance receiver -> station
    double bearing_deg = 0.0;    // true-north bearing receiver -> station, [-180, 180)
};

std::vector<RadioWave> make_radio_waves(const std::vector<FmStation>& stations,
                                        double rx_lat_deg, double rx_lon_deg);

// Great-circle helpers (spherical earth, R = 6371008.8 m).
double haversine_distance_m(double lat1_deg, double lon1_deg, double lat2_deg, double lon2_deg);
// Initial bearing from point 1 to point 2, degrees in [-180, 180) relative to true north
// (positive = east), matching the --angle convention.
double initial_bearing_deg(double lat1_deg, double lon1_deg, double lat2_deg, double lon2_deg);