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
    double mag_rx0;
    double mag_rx1;
    double phi0;
    double phi1;
    double dphi_raw_rad;
    double dphi_calibrated_rad;
    double theta_calibrated_deg;
    double score;
    std::string callsign;
    std::string source_match;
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
                    int top_n_stations,
                    std::ofstream& csv_file) {
    // Copy rx0/rx1 to FFT buffers
    std::vector<std::complex<float>> fft_rx0 = rx0;
    std::vector<std::complex<float>> fft_rx1 = rx1;

    // Perform FFT
    fft_inplace(fft_rx0);
    fft_inplace(fft_rx1);

    // Detect peaks
    auto peaks = detect_peaks(fft_rx0);

    // Process peaks into station candidates
    std::map<double, Candidate> grouped_candidates;
    for (const auto& peak : peaks) {
        // Fix peak usage
        int bin = peak.first;
        double peak_mag = peak.second;

        double freq_offset_hz = bin * sample_rate_hz / FFT_LEN;
        double station_freq_hz = rf_center_hz + freq_offset_hz;
        double snapped_freq_hz = snap_to_nearest_channel(station_freq_hz, fm_channels);

        // Compute magnitudes and phases
        std::complex<double> rx0_val = fft_rx0[bin];
        std::complex<double> rx1_val = fft_rx1[bin];
        double mag_rx0 = std::abs(rx0_val);
        double mag_rx1 = std::abs(rx1_val);
        double phi0 = std::atan2(rx0_val.imag(), rx0_val.real());
        double phi1 = std::atan2(rx1_val.imag(), rx1_val.real());
        double dphi_raw_rad = wrap_to_pi(phi1 - phi0);
        double dphi_calibrated_rad = wrap_to_pi(dphi_raw_rad - calibration_bias_rad);

        // Convert to degrees
        // double dphi_raw_deg = dphi_raw_rad * 180.0 / M_PI;
        // double dphi_calibrated_deg = dphi_calibrated_rad * 180.0 / M_PI;

        // // Use dphi_calibrated_rad in AoA calculation
        // double lambda = c / station_freq_hz;
        // double x = dphi_calibrated_rad * lambda / (2.0 * M_PI * antenna_spacing_m);
        // double theta_calibrated_deg;
        // std::string needs_calibration;
        // if (std::abs(x) <= 1.0) {
        //     theta_calibrated_deg = std::asin(x) * 180.0 / M_PI;
        //     needs_calibration = "NO";
        // } else {
        //     theta_calibrated_deg = NAN;
        //     needs_calibration = "YES";
        // }

        // Convert to degrees
        double dphi_raw_deg = dphi_raw_rad * 180.0 / M_PI;
        double dphi_calibrated_deg = dphi_calibrated_rad * 180.0 / M_PI;

        // AoA calculation
        const double c = 299792458.0;

        // IMPORTANT: station_freq_hz must be in Hz, e.g. 98.1e6, not 98.1
        double lambda = c / station_freq_hz;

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

        Candidate candidate = {bin, freq_offset_hz, station_freq_hz, station_freq_hz / 1e6,
                               snapped_freq_hz, mag_rx0, mag_rx1, phi0, phi1,
                               dphi_raw_rad, dphi_calibrated_rad, theta_calibrated_deg,
                               mag_rx0, callsign, source_match};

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
    if (sorted_candidates.size() > top_n_stations) {
        sorted_candidates.resize(top_n_stations);
    }

    // Write to CSV
    int station_rank = 1;
    for (const auto& candidate : sorted_candidates) {
        csv_file << window_index << ","
                 << (window_index * FFT_LEN / sample_rate_hz) << ","
                 << station_rank++ << ","
                 << candidate.bin << ","
                 << candidate.freq_offset_hz << ","
                 << candidate.station_freq_hz << ","
                 << candidate.station_freq_mhz << ","
                 << candidate.snapped_freq_hz / 1e6 << ","
                 << candidate.callsign << ","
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
                 << candidate.source_match << "\n";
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

    std::string output_path = "../output/multistation_aoa_calibrated.csv";
    std::ofstream csv_file(output_path);
    csv_file << "window_index,time_sec,station_rank,bin,freq_offset_hz,station_freq_hz,station_freq_mhz,snapped_freq_mhz,callsign,score,mag_rx0,mag_rx1,dphi_raw_rad,dphi_raw_deg,calibration_bias_rad,dphi_calibrated_rad,dphi_calibrated_deg,theta_calibrated_deg,needs_calibration,source_match\n";

    std::vector<std::complex<float>> buffer(2 * FFT_LEN);
    std::vector<std::complex<float>> rx0(FFT_LEN);
    std::vector<std::complex<float>> rx1(FFT_LEN);
    

    std::map<double, std::string> station_db = parse_fmq_kml("../data/fmq.kml");
    std::vector<double> fm_channels = generate_fm_channels();

    double calibration_bias_rad = 0.0;
    int calibration_count = 0;

    // calibration pass here
    // update calibration_bias_rad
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
                       top_n_stations, csv_file);
        ++window_index;
    }

    // Restore calibration pass
    std::vector<double> calibration_dphis;
    for (int cal_window = 0; cal_window < 100 && input_file.read(reinterpret_cast<char*>(buffer.data()), buffer.size() * sizeof(std::complex<float>)); ++cal_window) {
        for (int i = 0; i < FFT_LEN; ++i) {
            rx0[i] = buffer[2 * i];
            rx1[i] = buffer[2 * i + 1];
        }

        fft_inplace(rx0);
        fft_inplace(rx1);

        auto peaks = detect_peaks(rx0);
        if (!peaks.empty()) {
            int strongest_bin = peaks[0].first;
            std::complex<double> rx0_val = rx0[strongest_bin];
            std::complex<double> rx1_val = rx1[strongest_bin];
            double phi0 = std::atan2(rx0_val.imag(), rx0_val.real());
            double phi1 = std::atan2(rx1_val.imag(), rx1_val.real());
            double dphi = wrap_to_pi(phi1 - phi0);
            calibration_dphis.push_back(dphi);
        }
    }

    calibration_bias_rad = std::accumulate(calibration_dphis.begin(), calibration_dphis.end(), 0.0) / calibration_dphis.size();
    std::cerr << "Calibration Bias (rad): " << calibration_bias_rad << "\n";
    std::cerr << "Calibration Bias (deg): " << (calibration_bias_rad * 180.0 / M_PI) << "\n";

    std::cout << "CSV output path: " << output_path << "\n";
    return 0;
}
