#include <iostream>
#include <fstream>
#include <vector>
#include <complex>
#include <cmath>
#include <algorithm>
#include <string>
#include <sstream>
#include <iomanip>
#include <filesystem>
#include <map>
#include <set>
#include <regex>
#include <numeric>
#include "fft.h" // Assuming existing FFT implementation is in fft.h

namespace fs = std::filesystem;

const double c = 3e8; // Speed of light in m/s
const int FFT_LEN = 8192;
const int IGNORE_BINS = 10; // Ignore DC and low-frequency bins
const double FM_CHANNEL_SPACING_HZ = 200e3;
const double CLUSTER_THRESHOLD_HZ = 100e3;
const double FM_MIN_FREQ_HZ = 87.9e6;
const double FM_MAX_FREQ_HZ = 107.9e6;
const double FM_ANALYSIS_BAND_HZ = 150e3;
const double MIN_BIN_WEIGHT = 1e-12;
const int FIR_TAPS = 129;
const double FIR_CUTOFF_HZ = 100e3;
const double XSPEC_MIN_SCORE = 2.5e-5;
const int XSPEC_MIN_SAMPLES = 1500;
const double XSPEC_MAX_ABS_PHASE_RAD = 1.0;
const double MIN_RX_MAG_FOR_XSPEC = 1.0;
const double THETA_SMOOTH_ALPHA = 0.3;
const double MAX_THETA_JUMP_DEG = 40.0;

// Add constants for the filtered-band cross-correlation method
// const double STATION_FILTER_BW_HZ = 200e3;
// const int LPF_TAPS = 101; // Updated number of taps for stronger filtering

// Step A: Add constants near existing constants
const int CORR_DECIMATION = 4;
const int CORR_MAX_STATIONS_PER_WINDOW = 3;

// Add constant for maximum correlation lag
// const int MAX_CORR_LAG = 20;

// Function to wrap angle to [-pi, pi]
double wrap_to_pi(double angle) {
    while (angle > M_PI) angle -= 2 * M_PI;
    while (angle < -M_PI) angle += 2 * M_PI;
    return angle;
}

// Parse fmq.kml to extract station information
std::map<double, std::string> parse_fmq_kml(const std::string& kml_path) {
    std::map<double, std::string> station_db;
    std::ifstream kml_file(kml_path);
    if (!kml_file) {
        std::cerr << "Error: Unable to open file " << kml_path << "\n";
        return station_db;
    }

    std::string line;
    std::regex network_link_regex(R"(<NetworkLink id=\"(.*?), (.*?), .*\">)");
    std::regex freq_regex(R"(<name>(\d+\.\d+)</name>)");
    std::smatch match;

    double freq = 0.0;
    std::string callsign, city;

    while (std::getline(kml_file, line)) {
        if (std::regex_search(line, match, network_link_regex)) {
            callsign = match[1];
            city = match[2];
        } else if (std::regex_search(line, match, freq_regex)) {
            freq = std::stod(match[1]);
            station_db[freq] = callsign + ", " + city;
        }
    }

    return station_db;
}

// Generate valid FM broadcast channel centers
std::vector<double> generate_fm_channels() {
    std::vector<double> channels;
    for (double freq = FM_MIN_FREQ_HZ; freq <= FM_MAX_FREQ_HZ; freq += FM_CHANNEL_SPACING_HZ) {
        channels.push_back(freq);
    }
    return channels;
}

// Detect local spectral peaks
std::vector<std::pair<int, double>> detect_peaks(const std::vector<std::complex<float>>& fft_data) {
    std::vector<std::pair<int, double>> peaks;
    for (int i = 1; i < FFT_LEN / 2 - 1; ++i) {
        double mag = std::abs(fft_data[i]);
        if (mag > std::abs(fft_data[i - 1]) && mag > std::abs(fft_data[i + 1])) {
            peaks.emplace_back(i, mag);
        }
    }
    return peaks;
}

// Merge nearby peaks within ±100 kHz
std::vector<double> merge_peaks(const std::vector<std::pair<int, double>>& peaks, double sample_rate_hz, double rf_center_hz) {
    std::vector<double> merged_peaks;
    for (const auto& peak : peaks) {
        double freq = rf_center_hz + ((peak.first - FFT_LEN / 2) * sample_rate_hz / FFT_LEN);
        if (merged_peaks.empty() || std::abs(freq - merged_peaks.back()) > CLUSTER_THRESHOLD_HZ) {
            merged_peaks.push_back(freq);
        }
    }
    return merged_peaks;
}

// Snap frequencies to nearest FM channel
std::vector<double> snap_to_fm_channels(const std::vector<double>& frequencies, const std::vector<double>& fm_channels) {
    std::vector<double> snapped_frequencies;
    for (double freq : frequencies) {
        auto it = std::min_element(fm_channels.begin(), fm_channels.end(), [freq](double a, double b) {
            return std::abs(a - freq) < std::abs(b - freq);
        });
        if (it != fm_channels.end()) {
            snapped_frequencies.push_back(*it);
        }
    }
    return snapped_frequencies;
}

// Define a struct for candidates
struct Candidate {
    int bin;
    double freq_offset_hz;
    double station_freq_hz;
    double station_freq_mhz;
    double snapped_freq_hz;
    double snapped_freq_mhz;
    double mag_rx0;
    double mag_rx1;
    double phi0;
    double phi1;
    double dphi_raw_rad;
    double dphi_calibrated_rad;
    double theta_calibrated_deg;
    double score;

    std::string station_id;
    std::string callsign;
    std::string station_name;
    std::string city;
    std::string hd_radio;
    std::string has_repeaters_or_boosters;
    std::string use_for_aoa;
    bool trusted_for_aoa;
    bool metadata_found;
    std::string exclude_reason;
    std::string source_match;
    int bins_used; // Add bins_used as the last field
    int corr_samples_used; // Add to Candidate struct

    // FCC transmitter geometry (from station metadata). expected_bearing_deg is
    // the tx bearing from the reference point used by fetch_fcc_fm.py; set that
    // reference to the receiver location to compare against theta_calibrated_deg.
    double tx_lat;
    double tx_lon;
    double erp_kw;
    double haat_m;
    std::string fcc_class;
    double expected_bearing_deg;
};

// Function to snap to the nearest FM channel
double snap_to_nearest_channel(double freq, const std::vector<double>& fm_channels) {
    double closest_channel = fm_channels[0];
    double min_diff = std::abs(freq - closest_channel);
    for (const auto& channel : fm_channels) {
        double diff = std::abs(freq - channel);
        if (diff < min_diff) {
            closest_channel = channel;
            min_diff = diff;
        }
    }
    return closest_channel;
}

// Struct for station metadata
struct StationMetadata {
    double freq_mhz;
    std::string callsign;
    std::string station_name;
    std::string city;
    std::string hd_radio;
    std::string has_repeaters_or_boosters;
    std::string exclude_reason;
    std::string use_for_aoa;
    std::string source_url;
    // Appended FCC FM Query columns (fetch_fcc_fm.py). Absent in legacy CSVs.
    double lat = NAN;
    double lon = NAN;
    double erp_kw = NAN;
    double haat_m = NAN;
    std::string fcc_class;
    std::string fcc_status;
    double distance_mi = NAN;
    double bearing_from_ref_deg = NAN;  // tx bearing from the reference point in fetch_fcc_fm.py
    std::string facility_id;
    std::string licensee;
};

static std::string trim_copy(const std::string& s) {
    size_t start = s.find_first_not_of(" \t\r\n");
    if (start == std::string::npos) return "";
    size_t end = s.find_last_not_of(" \t\r\n");
    return s.substr(start, end - start + 1);
}

static std::string upper_copy(std::string s) {
    std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) {
        return static_cast<char>(std::toupper(c));
    });
    return s;
}

static bool is_yes(const std::string& s) {
    std::string v = upper_copy(trim_copy(s));
    return v == "YES" || v == "TRUE" || v == "1";
}

static double parse_double_or(const std::string& s, double fallback) {
    std::string v = trim_copy(s);
    if (v.empty()) return fallback;
    try {
        return std::stod(v);
    } catch (...) {
        return fallback;
    }
}

static std::vector<std::string> parse_csv_line(const std::string& line) {
    std::vector<std::string> fields;
    std::string cur;
    bool in_quotes = false;

    for (size_t i = 0; i < line.size(); ++i) {
        char ch = line[i];
        if (ch == '"') {
            if (in_quotes && i + 1 < line.size() && line[i + 1] == '"') {
                cur.push_back('"');
                ++i;
            } else {
                in_quotes = !in_quotes;
            }
        } else if (ch == ',' && !in_quotes) {
            fields.push_back(trim_copy(cur));
            cur.clear();
        } else {
            cur.push_back(ch);
        }
    }
    fields.push_back(trim_copy(cur));
    return fields;
}

static std::string csv_escape(const std::string& s) {
    if (s.find_first_of(",\"\n\r") == std::string::npos) return s;
    std::string out = "\"";
    for (char ch : s) {
        if (ch == '"') out += "\"\"";
        else out.push_back(ch);
    }
    out += "\"";
    return out;
}

// Format a lat/lon to 6 decimals (~0.1 m) without disturbing the stream's
// default precision used for the other columns. Emits "nan" when unset.
static std::string fmt_coord(double v) {
    if (std::isnan(v)) return "nan";
    std::ostringstream o;
    o << std::fixed << std::setprecision(6) << v;
    return o.str();
}

// Load station metadata from CSV file
std::map<double, StationMetadata> load_station_metadata(const std::string& filepath) {
    std::map<double, StationMetadata> metadata_map;
    std::ifstream file(filepath);
    if (!file.is_open()) {
        std::cerr << "Warning: Metadata file " << filepath << " not found. Running in diagnostics mode.\n";
        return metadata_map;
    }

    std::string line;
    std::getline(file, line); // header
    while (std::getline(file, line)) {
        std::string trimmed = trim_copy(line);
        if (trimmed.empty() || trimmed[0] == '#') continue;

        auto fields = parse_csv_line(line);
        if (fields.size() < 9) continue;

        StationMetadata metadata;
        try {
            metadata.freq_mhz = std::stod(fields[0]);
        } catch (...) {
            continue;
        }
        metadata.callsign = fields[1];
        metadata.station_name = fields[2];
        metadata.city = fields[3];
        metadata.hd_radio = fields[4].empty() ? "UNKNOWN" : upper_copy(fields[4]);
        metadata.has_repeaters_or_boosters = fields[5].empty() ? "UNKNOWN" : upper_copy(fields[5]);
        metadata.exclude_reason = fields[6];
        metadata.use_for_aoa = fields[7].empty() ? "NO" : upper_copy(fields[7]);
        metadata.source_url = fields[8];

        // Appended FCC columns (fetch_fcc_fm.py). Tolerate legacy 9-column CSVs.
        if (fields.size() > 9)  metadata.lat = parse_double_or(fields[9], NAN);
        if (fields.size() > 10) metadata.lon = parse_double_or(fields[10], NAN);
        if (fields.size() > 11) metadata.erp_kw = parse_double_or(fields[11], NAN);
        if (fields.size() > 12) metadata.haat_m = parse_double_or(fields[12], NAN);
        if (fields.size() > 13) metadata.fcc_class = fields[13];
        if (fields.size() > 14) metadata.fcc_status = fields[14];
        if (fields.size() > 15) metadata.distance_mi = parse_double_or(fields[15], NAN);
        if (fields.size() > 16) metadata.bearing_from_ref_deg = parse_double_or(fields[16], NAN);
        if (fields.size() > 17) metadata.facility_id = fields[17];
        if (fields.size() > 18) metadata.licensee = fields[18];

        double snapped_freq = std::round(metadata.freq_mhz * 10.0) / 10.0;
        metadata_map[snapped_freq] = metadata;
    }

    return metadata_map;
}

// Band phase computation result
struct BandPhaseResult {
    double dphi_rad;
    double mag_rx0_sum;
    double mag_rx1_sum;
    double score;
    int bins_used;
};

// Compute phase difference and other metrics over a band of FFT bins
BandPhaseResult compute_band_phase(
    const std::vector<std::complex<float>>& fft_rx0,
    const std::vector<std::complex<float>>& fft_rx1,
    int center_bin,
    double sample_rate_hz) {

    BandPhaseResult result = {0.0, 0.0, 0.0, 0.0, 0};
    double bin_hz = sample_rate_hz / FFT_LEN;
    int half_bins = static_cast<int>(std::round((FM_ANALYSIS_BAND_HZ / 2.0) / bin_hz));
    std::complex<double> weighted_sum(0.0, 0.0);

    for (int b = center_bin - half_bins; b <= center_bin + half_bins; ++b) {
        if (b <= IGNORE_BINS || b >= FFT_LEN / 2) continue;

        std::complex<double> v0 = fft_rx0[b];
        std::complex<double> v1 = fft_rx1[b];
        double mag0 = std::abs(v0);
        double mag1 = std::abs(v1);
        std::complex<double> cross = v1 * std::conj(v0);
        double cross_mag = std::abs(cross);

        if (cross_mag < MIN_BIN_WEIGHT) continue;

        weighted_sum += cross;
        result.mag_rx0_sum += mag0;
        result.mag_rx1_sum += mag1;
        result.bins_used++;
    }

    if (result.bins_used > 0) {
        result.dphi_rad = std::arg(weighted_sum);
        result.score = std::min(result.mag_rx0_sum, result.mag_rx1_sum) / std::max(1, result.bins_used);
    }

    return result;
}

// Function to make phase physically valid
double make_phase_physically_valid(double dphi, double lambda, double antenna_spacing_m) {
    double max_phase = 2.0 * M_PI * antenna_spacing_m / lambda;

    double best = dphi;
    double best_abs = std::abs(dphi);

    for (int k = -2; k <= 2; k++) {
        double candidate = dphi + 2.0 * M_PI * k;
        if (std::abs(candidate) <= max_phase && std::abs(candidate) < best_abs) {
            best = candidate;
            best_abs = std::abs(candidate);
        }
    }

    return best;
}
struct CrossSpectrumResult {
    double dphi_rad;
    double score;
    int samples_used;
};

std::vector<float> design_lowpass_fir(double cutoff_hz, double sample_rate_hz, int taps) {
    std::vector<float> h(taps);
    int mid = taps / 2;
    double fc = cutoff_hz / sample_rate_hz;

    double sum = 0.0;
    for (int n = 0; n < taps; ++n) {
        int k = n - mid;

        double sinc;
        if (k == 0) {
            sinc = 2.0 * fc;
        } else {
            sinc = std::sin(2.0 * M_PI * fc * k) / (M_PI * k);
        }

        double window = 0.54 - 0.46 * std::cos(2.0 * M_PI * n / (taps - 1));
        h[n] = static_cast<float>(sinc * window);
        sum += h[n];
    }

    for (auto& v : h) {
        v = static_cast<float>(v / sum);
    }

    return h;
}

std::vector<std::complex<float>> mix_to_baseband(
    const std::vector<std::complex<float>>& x,
    double freq_offset_hz,
    double sample_rate_hz
) {
    std::vector<std::complex<float>> y(x.size());

    for (size_t n = 0; n < x.size(); ++n) {
        double phase = -2.0 * M_PI * freq_offset_hz * static_cast<double>(n) / sample_rate_hz;
        y[n] = x[n] * std::exp(std::complex<float>(0.0f, static_cast<float>(phase)));
    }

    return y;
}

std::vector<std::complex<float>> apply_fir(
    const std::vector<std::complex<float>>& x,
    const std::vector<float>& h
) {
    std::vector<std::complex<float>> y(x.size(), std::complex<float>(0.0f, 0.0f));
    int taps = static_cast<int>(h.size());
    int half = taps / 2;

    for (size_t n = 0; n < x.size(); ++n) {
        std::complex<float> acc(0.0f, 0.0f);

        for (int k = 0; k < taps; ++k) {
            int idx = static_cast<int>(n) + k - half;
            if (idx >= 0 && idx < static_cast<int>(x.size())) {
                acc += h[k] * x[idx];
            }
        }

        y[n] = acc;
    }

    return y;
}

std::vector<std::complex<float>> decimate_signal(
    const std::vector<std::complex<float>>& x,
    int decimation
) {
    std::vector<std::complex<float>> y;
    y.reserve((x.size() + decimation - 1) / decimation);

    for (size_t n = 0; n < x.size(); n += decimation) {
        y.push_back(x[n]);
    }

    return y;
}

CrossSpectrumResult compute_cross_spectrum_phase(
    const std::vector<std::complex<float>>& rx0_time,
    const std::vector<std::complex<float>>& rx1_time,
    double station_freq_hz,
    double rf_center_hz,
    double sample_rate_hz
) {
    double freq_offset_hz = station_freq_hz - rf_center_hz;

    auto bb0 = mix_to_baseband(rx0_time, freq_offset_hz, sample_rate_hz);
    auto bb1 = mix_to_baseband(rx1_time, freq_offset_hz, sample_rate_hz);

    auto fir = design_lowpass_fir(FIR_CUTOFF_HZ, sample_rate_hz, FIR_TAPS);

    auto f0_full = apply_fir(bb0, fir);
    auto f1_full = apply_fir(bb1, fir);

    auto f0 = decimate_signal(f0_full, CORR_DECIMATION);
    auto f1 = decimate_signal(f1_full, CORR_DECIMATION);

    size_t n_used = std::min(f0.size(), f1.size());
    std::complex<double> cross_sum(0.0, 0.0);

    for (size_t n = 0; n < n_used; ++n) {
        cross_sum += static_cast<std::complex<double>>(f1[n]) *
                     std::conj(static_cast<std::complex<double>>(f0[n]));
    }

    if (n_used == 0 || std::abs(cross_sum) < 1e-12) {
        return {0.0, 0.0, 0};
    }

    return {
        std::arg(cross_sum),
        std::abs(cross_sum) / static_cast<double>(n_used),
        static_cast<int>(n_used)
    };
}

// Main processing function
void process_window(const std::vector<std::complex<float>>& rx0,
                    const std::vector<std::complex<float>>& rx1,
                    double sample_rate_hz,
                    double rf_center_hz,
                    double antenna_spacing_m,
                    int window_index,
                    double calibration_bias_rad,
                    const std::map<double, std::string>& station_db,
                    const std::vector<double>& fm_channels,
                    const std::map<double, StationMetadata>& station_metadata,
                    int top_n_stations,
                    std::ofstream& csv_file) {
    // Copy rx0/rx1 to FFT buffers
    std::vector<std::complex<float>> fft_rx0 = rx0;
    std::vector<std::complex<float>> fft_rx1 = rx1;

    // Preserve time-domain copies before FFT
    std::vector<std::complex<float>> rx0_time = rx0;
    std::vector<std::complex<float>> rx1_time = rx1;

    // Perform FFT
    fft_inplace(fft_rx0);
    fft_inplace(fft_rx1);

    // Detect peaks
    auto peaks = detect_peaks(fft_rx0);

    // Process peaks into station candidates
    std::map<double, Candidate> grouped_candidates;
    for (const auto& peak : peaks) {
        int bin = peak.first;
        double peak_mag = peak.second;

        double freq_offset_hz = bin * sample_rate_hz / FFT_LEN;
        double station_freq_hz = rf_center_hz + freq_offset_hz;
        double snapped_freq_hz = snap_to_nearest_channel(station_freq_hz, fm_channels);

        int snapped_center_bin = static_cast<int>(
            std::round((snapped_freq_hz - rf_center_hz) * FFT_LEN / sample_rate_hz)
        );

        if (snapped_center_bin <= IGNORE_BINS || snapped_center_bin >= FFT_LEN / 2) {
            continue; // Skip this candidate
        }

        BandPhaseResult band = compute_band_phase(
            fft_rx0,
            fft_rx1,
            snapped_center_bin,
            sample_rate_hz
        );

        double mag_rx0 = band.bins_used > 0 ? band.mag_rx0_sum / band.bins_used : 0.0;
        double mag_rx1 = band.bins_used > 0 ? band.mag_rx1_sum / band.bins_used : 0.0;

        double dphi_raw_rad = wrap_to_pi(band.dphi_rad);
        double score = band.score;
        int corr_samples_used = 0;

        double phi0 = std::atan2(fft_rx0[bin].imag(), fft_rx0[bin].real());
        double phi1 = std::atan2(fft_rx1[bin].imag(), fft_rx1[bin].real());

        // Convert to degrees
        double dphi_raw_deg = dphi_raw_rad * 180.0 / M_PI;

        // AoA calculation
        const double c = 299792458.0;
        double lambda = c / station_freq_hz;

        double dphi_calibrated_rad = dphi_raw_rad - calibration_bias_rad;
        dphi_calibrated_rad = make_phase_physically_valid(
            dphi_calibrated_rad,
            lambda,
            antenna_spacing_m
        );

        double dphi_calibrated_deg = dphi_calibrated_rad * 180.0 / M_PI;
        double x = dphi_calibrated_rad * lambda / (2.0 * M_PI * antenna_spacing_m);

        double theta_calibrated_deg = NAN;
        std::string needs_calibration = "YES";

        if (std::abs(x) <= 1.0) {
            theta_calibrated_deg = std::asin(x) * 180.0 / M_PI;
            needs_calibration = "NO";
        }
        std::string callsign = "UNKNOWN";
        std::string source_match = "UNKNOWN_CHANNEL";
        if (station_db.count(snapped_freq_hz)) {
            callsign = station_db.at(snapped_freq_hz);
            source_match = "KML_MATCH";
        }

        // Station metadata lookup. Keep diagnostics even when not trusted.
        double snapped_freq_mhz = std::round((snapped_freq_hz / 1e6) * 10.0) / 10.0;
        
        std::ostringstream sid;
        sid << std::fixed << std::setprecision(1) << snapped_freq_mhz << "MHz";
        std::string station_id = sid.str();

        std::string station_name = "UNKNOWN";
        std::string city = "UNKNOWN";
        std::string hd_radio = "NO";
        std::string has_repeaters_or_boosters = "NO";
        std::string exclude_reason = "";
        std::string use_for_aoa = "NO";
        bool metadata_found = false;

        double tx_lat = NAN, tx_lon = NAN, erp_kw = NAN, haat_m = NAN;
        double expected_bearing_deg = NAN;
        std::string fcc_class = "";

        auto metadata_it = station_metadata.find(snapped_freq_mhz);
        if (metadata_it != station_metadata.end()) {
            const auto& metadata = metadata_it->second;
            station_id = metadata.callsign.empty() ? station_id : metadata.callsign;
            callsign = metadata.callsign.empty() ? callsign : metadata.callsign;
            station_name = metadata.station_name.empty() ? "UNKNOWN" : metadata.station_name;
            city = metadata.city.empty() ? "UNKNOWN" : metadata.city;
            hd_radio = metadata.hd_radio.empty() ? "UNKNOWN" : metadata.hd_radio;
            has_repeaters_or_boosters = metadata.has_repeaters_or_boosters.empty() ? "UNKNOWN" : metadata.has_repeaters_or_boosters;
            exclude_reason = metadata.exclude_reason;
            use_for_aoa = metadata.use_for_aoa.empty() ? "NO" : metadata.use_for_aoa;
            tx_lat = metadata.lat;
            tx_lon = metadata.lon;
            erp_kw = metadata.erp_kw;
            haat_m = metadata.haat_m;
            fcc_class = metadata.fcc_class;
            expected_bearing_deg = metadata.bearing_from_ref_deg;
            metadata_found = true;
        }

        bool trusted_for_aoa = metadata_found && is_yes(use_for_aoa) && !is_yes(has_repeaters_or_boosters);
        if (!trusted_for_aoa && exclude_reason.empty()) {
            if (!metadata_found) exclude_reason = "metadata missing";
            else if (!is_yes(use_for_aoa)) exclude_reason = "not enabled for final AoA";
            else if (is_yes(has_repeaters_or_boosters)) exclude_reason = "has repeaters/boosters";
        }

        Candidate candidate = {bin, freq_offset_hz, station_freq_hz, station_freq_hz / 1e6,
                               snapped_freq_hz, snapped_freq_hz / 1e6, mag_rx0, mag_rx1, phi0, phi1,
                               dphi_raw_rad, dphi_calibrated_rad, theta_calibrated_deg,
                               score, station_id, callsign, station_name, city, hd_radio,
                               has_repeaters_or_boosters, use_for_aoa, trusted_for_aoa,
                               metadata_found, exclude_reason, source_match, band.bins_used, corr_samples_used,
                               tx_lat, tx_lon, erp_kw, haat_m, fcc_class, expected_bearing_deg};

        if (!grouped_candidates.count(snapped_freq_hz) ||
            grouped_candidates[snapped_freq_hz].score < candidate.score) {
            grouped_candidates[snapped_freq_hz] = candidate;
        }

        // Add debug print for the first window
        if (window_index == 0 && bin == 1408) {
            std::cerr << "DEBUG AoA\n"
                    << "station_freq_hz=" << station_freq_hz << "\n"
                    << "lambda=" << lambda << "\n"
                    << "dphi_raw_deg=" << dphi_raw_deg << "\n"
                    << "cal_bias_deg=" << calibration_bias_rad * 180.0 / M_PI << "\n"
                    << "dphi_cal_deg=" << dphi_calibrated_deg << "\n"
                    << "x=" << x << "\n"
                    << "theta=" << theta_calibrated_deg << "\n";
        }
    }

    // Sort and limit to top_n_stations
    std::vector<Candidate> sorted_candidates;
    for (const auto& [freq, candidate] : grouped_candidates) {
        sorted_candidates.push_back(candidate);
    }
    std::sort(sorted_candidates.begin(), sorted_candidates.end(), [](const Candidate& a, const Candidate& b) {
        return a.score > b.score;
    });
    

    std::vector<Candidate> separated_candidates;

    for (const auto& candidate : sorted_candidates) {
        bool too_close = false;

        for (const auto& accepted : separated_candidates) {
            double diff_mhz = std::abs(
                (candidate.snapped_freq_hz / 1e6) -
                (accepted.snapped_freq_hz / 1e6)
            );

            if (diff_mhz <= 0.25) {
                too_close = true;
                break;
            }
        }

        if (!too_close) {
            separated_candidates.push_back(candidate);
        }
    }
    double weighted_theta = 0.0;
    double total_weight = 0.0;

    for (const auto& candidate : sorted_candidates) {
        if (!candidate.trusted_for_aoa || std::isnan(candidate.theta_calibrated_deg))
            continue;

        double w = std::log(1 + candidate.score * 1e5);

        if (candidate.station_id == "WXRD") {
            w *= 0.2;
        }

        weighted_theta += w * candidate.theta_calibrated_deg;
        total_weight += w;
    }

    double fused_theta = NAN;
    if (total_weight > 0.0) {
        fused_theta = weighted_theta / total_weight;
    }


    static double prev_fused_theta = NAN;

    if (!std::isnan(fused_theta)) {
        if (!std::isnan(prev_fused_theta)) {
            fused_theta = 0.85 * prev_fused_theta + 0.15 * fused_theta;
        }
        prev_fused_theta = fused_theta;
    }
    // ===== LOG IT =====
    if (!std::isnan(fused_theta)) {
        std::cout << "FUSED THETA: " << fused_theta << std::endl;
    }

    sorted_candidates = separated_candidates;

    if (sorted_candidates.size() > top_n_stations) {
        sorted_candidates.resize(top_n_stations);
    }
    

    int corr_count = 0;
    for (auto& candidate : sorted_candidates) {
        if (corr_count >= CORR_MAX_STATIONS_PER_WINDOW) break;

        if (candidate.metadata_found && candidate.trusted_for_aoa) {
            CrossSpectrumResult xs = compute_cross_spectrum_phase(
                rx0_time,
                rx1_time,
                candidate.station_freq_hz,
                rf_center_hz,
                sample_rate_hz
            );
            if (candidate.mag_rx0 < MIN_RX_MAG_FOR_XSPEC || candidate.mag_rx1 < MIN_RX_MAG_FOR_XSPEC){
                continue;
            }

            if (xs.samples_used > XSPEC_MIN_SAMPLES && xs.score > XSPEC_MIN_SCORE && std::abs(xs.dphi_rad) < 2.5) {

                double xs_dphi_raw = std::atan2(std::sin(xs.dphi_rad), std::cos(xs.dphi_rad));
                if (std::abs(xs_dphi_raw) > XSPEC_MAX_ABS_PHASE_RAD) {
                    continue;
                }
                static std::map<std::string, double> prev_phase;

                // bool stable = true;
                // if (prev_phase.count(candidate.station_id)) {
                //     double delta = std::abs(xs_dphi_raw - prev_phase[candidate.station_id]);
                //     if (delta > 0.5) {
                //         stable = false;
                //     }
                // }

                prev_phase[candidate.station_id] = xs_dphi_raw;

                // if (!stable) {
                //     continue;
                // }
                const double c = 299792458.0;
                double lambda = c / candidate.station_freq_hz;

                double xs_dphi_cal = wrap_to_pi(xs_dphi_raw - calibration_bias_rad);
                xs_dphi_cal = make_phase_physically_valid(
                    xs_dphi_cal,
                    lambda,
                    antenna_spacing_m
                );

                double x = xs_dphi_cal * lambda / (2.0 * M_PI * antenna_spacing_m);
                candidate.corr_samples_used = xs.samples_used;

                if (std::abs(x) <= 1.0) {
                    candidate.dphi_raw_rad = xs_dphi_raw;
                    candidate.dphi_calibrated_rad = xs_dphi_cal;
                    candidate.theta_calibrated_deg = std::asin(x) * 180.0 / M_PI;
                    candidate.score = xs.score * candidate.mag_rx0 * candidate.mag_rx1;
                }
                if (corr_count < 5) {
                    std::cout << "XSPEC ACCEPTED station_id=" << candidate.station_id
                            << " samples_used=" << xs.samples_used
                            << " xspec_score=" << xs.score
                            << " dphi_xspec_deg=" << xs.dphi_rad * 180.0 / M_PI
                            << "\n";
                }
                corr_count++;
            }
        }
    }

    static std::map<std::string, double> prev_theta_by_station;
    for (auto& candidate : sorted_candidates) {
        if (!candidate.trusted_for_aoa || std::isnan(candidate.theta_calibrated_deg)) {
            continue;
        }

        auto it = prev_theta_by_station.find(candidate.station_id);

        if (it != prev_theta_by_station.end()) {
            double prev_theta = it->second;
            double jump = std::abs(candidate.theta_calibrated_deg - prev_theta);

            if (jump > MAX_THETA_JUMP_DEG) {
                candidate.theta_calibrated_deg = prev_theta;
            } else {
                candidate.theta_calibrated_deg =
                    (1.0 - THETA_SMOOTH_ALPHA) * prev_theta +
                    THETA_SMOOTH_ALPHA * candidate.theta_calibrated_deg;
            }
        }

        prev_theta_by_station[candidate.station_id] = candidate.theta_calibrated_deg;
    }
    // Write to CSV
    int station_rank = 1;
    for (const auto& candidate : sorted_candidates) {
        csv_file << window_index << ","
                 << (window_index * FFT_LEN / sample_rate_hz) << ","
                 << station_rank++ << ","
                 << csv_escape(candidate.station_id) << ","
                 << candidate.bin << ","
                 << candidate.freq_offset_hz << ","
                 << candidate.station_freq_hz << ","
                 << candidate.station_freq_mhz << ","
                 << candidate.snapped_freq_mhz << ","
                 << csv_escape(candidate.callsign) << ","
                 << csv_escape(candidate.station_name) << ","
                 << csv_escape(candidate.city) << ","
                 << candidate.hd_radio << ","
                 << candidate.has_repeaters_or_boosters << ","
                 << candidate.use_for_aoa << ","
                 << (candidate.trusted_for_aoa ? "YES" : "NO") << ","
                 << csv_escape(candidate.exclude_reason) << ","
                 << (candidate.metadata_found ? "YES" : "NO") << ","
                 << candidate.score << ","
                 << candidate.mag_rx0 << ","
                 << candidate.mag_rx1 << ","
                 << candidate.dphi_raw_rad << ","
                 << (candidate.dphi_raw_rad * 180.0 / M_PI) << ","
                 << calibration_bias_rad << ","
                 << candidate.dphi_calibrated_rad << ","
                 << (candidate.dphi_calibrated_rad * 180.0 / M_PI) << ","
                 << candidate.theta_calibrated_deg << ","
                 << (std::isnan(candidate.theta_calibrated_deg) ? "YES" : "NO") << ","
                 << candidate.source_match << ","
                 << candidate.bins_used << ","
                 << candidate.corr_samples_used << ","
                 << fmt_coord(candidate.tx_lat) << ","
                 << fmt_coord(candidate.tx_lon) << ","
                 << candidate.erp_kw << ","
                 << candidate.haat_m << ","
                 << csv_escape(candidate.fcc_class) << ","
                 << candidate.expected_bearing_deg << "\n";
    }
}

int main(int argc, char* argv[]) {
    if (argc != 7) {
        std::cerr << "Usage: " << argv[0] << " <file_path> <sample_rate_hz> <rf_center_hz> <antenna_spacing_m> <num_windows> <top_n_stations>\n";
        return 1;
    }

    std::string file_path = argv[1];
    double sample_rate_hz = std::stod(argv[2]);
    double rf_center_hz = std::stod(argv[3]);
    double antenna_spacing_m = std::stod(argv[4]);
    int num_windows = std::stoi(argv[5]);
    int top_n_stations = std::stoi(argv[6]);

    std::ifstream input_file(file_path, std::ios::binary);
    if (!input_file) {
        std::cerr << "Error: Unable to open file " << file_path << "\n";
        return 1;
    }

    std::vector<std::complex<float>> buffer(2 * FFT_LEN);
    std::vector<std::complex<float>> rx0(FFT_LEN);
    std::vector<std::complex<float>> rx1(FFT_LEN);

    std::map<double, std::string> station_db = parse_fmq_kml("../data/fmq.kml");
    std::vector<double> fm_channels = generate_fm_channels();
    std::map<double, StationMetadata> station_metadata = load_station_metadata("../data/chicago_fm_station_metadata.csv");

    // PASS 1: estimate calibration bias before writing CSV rows.
    double calibration_bias_rad = 0.0;
    std::vector<double> calibration_dphis;

    int cal_window = 0;
    while (cal_window < num_windows &&
           input_file.read(reinterpret_cast<char*>(buffer.data()),
                           buffer.size() * sizeof(std::complex<float>))) {
        for (int i = 0; i < FFT_LEN; ++i) {
            rx0[i] = buffer[2 * i];
            rx1[i] = buffer[2 * i + 1];
        }

        fft_inplace(rx0);
        fft_inplace(rx1);

        auto peaks = detect_peaks(rx0);
        if (!peaks.empty()) {
            int strongest_bin = peaks[0].first;
            BandPhaseResult band = compute_band_phase(rx0, rx1, strongest_bin, sample_rate_hz);
            if (band.bins_used > 0) {
                double dphi = wrap_to_pi(band.dphi_rad);
                calibration_dphis.push_back(dphi);
            }
        }

        ++cal_window;
    }

    if (!calibration_dphis.empty()) {
        calibration_bias_rad = std::accumulate(calibration_dphis.begin(),
                                               calibration_dphis.end(), 0.0) /
                               static_cast<double>(calibration_dphis.size());
    } else {
        std::cerr << "Warning: no calibration peaks found; using zero calibration bias.\n";
    }

    std::cerr << "Calibration Bias (rad): " << calibration_bias_rad << "\n";
    std::cerr << "Calibration Bias (deg): " << (calibration_bias_rad * 180.0 / M_PI) << "\n";

    // Rewind file for PASS 2.
    input_file.clear();
    input_file.seekg(0, std::ios::beg);
    if (!input_file) {
        std::cerr << "Error: Unable to rewind file " << file_path << "\n";
        return 1;
    }

    std::string output_path = "../output/multistation_aoa_calibrated.csv";
    std::ofstream csv_file(output_path);
    if (!csv_file) {
        std::cerr << "Error: Unable to open output file " << output_path << "\n";
        return 1;
    }

    csv_file << "window_index,time_sec,station_rank,station_id,bin,freq_offset_hz,station_freq_hz,station_freq_mhz,snapped_freq_mhz,callsign,station_name,city,hd_radio,has_repeaters_or_boosters,use_for_aoa,trusted_for_aoa,exclude_reason,metadata_found,score,mag_rx0,mag_rx1,dphi_raw_rad,dphi_raw_deg,calibration_bias_rad,dphi_calibrated_rad,dphi_calibrated_deg,theta_calibrated_deg,needs_calibration,source_match,bins_used,corr_samples_used,tx_lat,tx_lon,erp_kw,haat_m,fcc_class,expected_bearing_deg\n";

    // PASS 2: process windows with calibrated bias and write CSV.
    int window_index = 0;
    while (window_index < num_windows &&
           input_file.read(reinterpret_cast<char*>(buffer.data()),
                           buffer.size() * sizeof(std::complex<float>))) {
        for (int i = 0; i < FFT_LEN; ++i) {
            rx0[i] = buffer[2 * i];
            rx1[i] = buffer[2 * i + 1];
        }

        process_window(rx0, rx1, sample_rate_hz, rf_center_hz, antenna_spacing_m,
                       window_index, calibration_bias_rad, station_db, fm_channels,
                       station_metadata, top_n_stations, csv_file);
        ++window_index;
    }

    std::cout << "CSV output path: " << output_path << "\n";
    return 0;
}
