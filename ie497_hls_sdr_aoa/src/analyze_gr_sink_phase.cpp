#include "gr_complex_sink_reader.h"
#include "fft.h"
#include <iostream>
#include <vector>
#include <algorithm>
#include <cmath>
#include <complex>
#include <stdexcept>

constexpr float PI = 3.14159265358979323846f;

float wrap_to_pi(float angle) {
    while (angle > PI) angle -= 2 * PI;
    while (angle < -PI) angle += 2 * PI;
    return angle;
}

int main(int argc, char* argv[]) {
    if (argc < 3) {
        std::cerr << "Usage: " << argv[0] << " <file_path> <sample_rate_hz> [<rf_center_hz> <antenna_spacing_m>]" << std::endl;
        return 1;
    }

    std::string filePath = argv[1];
    float sampleRate = std::stof(argv[2]);
    float rfCenterHz = (argc > 3) ? std::stof(argv[3]) : 0.0f;
    float antennaSpacingM = (argc > 4) ? std::stof(argv[4]) : 0.0f;

    size_t numSamplesToRead = 1000000; // Default to 1,000,000 samples

    try {
        GRComplexSinkReader reader(filePath, numSamplesToRead);
        reader.inspect();

        // Extract RX0 and RX1 samples
        const auto& rx0 = reader.getRx0();
        const auto& rx1 = reader.getRx1();

        if (rx0.size() < 8192 || rx1.size() < 8192) {
            throw std::runtime_error("Not enough samples to perform FFT.");
        }

        // Take the first 8192 samples from each channel
        std::vector<std::complex<float>> rx0_fft(rx0.begin(), rx0.begin() + 8192);
        std::vector<std::complex<float>> rx1_fft(rx1.begin(), rx1.begin() + 8192);

        // Perform FFT
        fft_inplace(rx0_fft);
        fft_inplace(rx1_fft);

        // Find the strongest shared peak bin (excluding DC and first few bins)
        size_t peakBin = 0;
        float maxMagnitude = 0.0f;
        for (size_t k = 1; k < 8192; ++k) { // Start from bin 1 to exclude DC
            float magnitude = std::abs(rx0_fft[k]);
            if (magnitude > maxMagnitude) {
                maxMagnitude = magnitude;
                peakBin = k;
            }
        }

        // Compute phase difference
        float phi0 = std::atan2(rx0_fft[peakBin].imag(), rx0_fft[peakBin].real());
        float phi1 = std::atan2(rx1_fft[peakBin].imag(), rx1_fft[peakBin].real());
        float dphi = wrap_to_pi(phi1 - phi0);

        // Print results
        std::cout << "FFT Length: 8192" << std::endl;
        std::cout << "Peak Bin: " << peakBin << std::endl;
        float freqOffset = (static_cast<float>(peakBin) / 8192) * sampleRate;
        if (peakBin > 8192 / 2) {
            freqOffset -= sampleRate;
        }
        std::cout << "Frequency Offset: " << freqOffset << " Hz" << std::endl;
        std::cout << "RX0 Magnitude at Peak: " << std::abs(rx0_fft[peakBin]) << std::endl;
        std::cout << "RX1 Magnitude at Peak: " << std::abs(rx1_fft[peakBin]) << std::endl;
        std::cout << "Phi0: " << phi0 << " radians" << std::endl;
        std::cout << "Phi1: " << phi1 << " radians" << std::endl;
        std::cout << "Delta Phi (dphi): " << dphi << " radians" << std::endl;
        std::cout << "Delta Phi (dphi): " << (dphi * 180.0f / PI) << " degrees" << std::endl;

        // Optional AoA estimation
        if (rfCenterHz > 0.0f && antennaSpacingM > 0.0f) {
            float lambda = 3e8 / rfCenterHz;
            float theta = std::asin((dphi * lambda) / (2 * PI * antennaSpacingM)) * (180.0f / PI);
            std::cout << "Estimated AoA (Theta): " << theta << " degrees" << std::endl;
        }

    } catch (const std::exception& e) {
        std::cerr << "Error: " << e.what() << std::endl;
        return 1;
    }

    return 0;
}
