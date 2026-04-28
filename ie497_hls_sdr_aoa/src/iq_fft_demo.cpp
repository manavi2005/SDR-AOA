#include "../src/fft.h"
#include "../src/math_utils.h"
#include "../src/iq_file_reader.h"
#include <iostream>
#include <vector>
#include <complex>
#include <cmath>
#include <stdexcept>

int main(int argc, char* argv[]) {
    if (argc != 4) {
        std::cerr << "Usage: " << argv[0] << " <iq_file> <center_frequency_hz> <sample_rate_hz>" << std::endl;
        return 1;
    }

    std::string iq_file = argv[1];
    float center_frequency = std::stof(argv[2]);
    float sample_rate = std::stof(argv[3]);

    try {
        // Read IQ data
        size_t fft_size = 1024; // or 2048
        auto iq_data = read_rtlsdr_iq_u8(iq_file, fft_size);

        if (iq_data.size() < fft_size) {
            std::cerr << "Warning: Only " << iq_data.size() << " samples available, FFT size reduced." << std::endl;
            fft_size = iq_data.size();
        }

        // Run FFT
        iq_data.resize(fft_size); // Ensure the size matches the FFT length
        fft_inplace(iq_data);

        // Debug: Print FFT output values
        for (size_t k = 0; k < fft_size; ++k) {
            std::cout << "Bin " << k << ": Magnitude = " << std::abs(iq_data[k]) << ", Phase = " << std::arg(iq_data[k]) << std::endl;
        }

        // Debug: Print FFT bin magnitudes and phases
        for (size_t k = 0; k < fft_size; ++k) {
            float magnitude = std::norm(iq_data[k]);
            float phase = std::arg(iq_data[k]);
            std::cout << "Bin " << k << ": Magnitude = " << magnitude << ", Phase = " << phase << std::endl;
        }

        // Find peak magnitude bin
        size_t peak_bin = 0;
        float max_magnitude = 0.0f;
        for (size_t k = 0; k < fft_size; ++k) {
            float magnitude = std::norm(iq_data[k]);
            if (magnitude > max_magnitude) {
                max_magnitude = magnitude;
                peak_bin = k;
            }
        }

        // Refine frequency offset calculation
        float frequency_offset = 0.0f;
        if (peak_bin >= fft_size / 2) {
            frequency_offset = (peak_bin - fft_size) * sample_rate / fft_size;
        } else {
            frequency_offset = peak_bin * sample_rate / fft_size;
        }

        // Debug: Verify frequency offset calculation
        std::cout << "Debug: Calculated frequency offset = " << frequency_offset << " Hz" << std::endl;

        float estimated_rf_frequency = center_frequency + frequency_offset;

        // Print results
        std::cout << "Number of samples read: " << iq_data.size() << std::endl;
        std::cout << "FFT length: " << fft_size << std::endl;
        std::cout << "Peak bin: " << peak_bin << std::endl;
        std::cout << "Peak frequency offset: " << frequency_offset << " Hz" << std::endl;
        std::cout << "Estimated RF frequency: " << estimated_rf_frequency << " Hz" << std::endl;

    } catch (const std::exception& e) {
        std::cerr << "Error: " << e.what() << std::endl;
        return 1;
    }

    return 0;
}
