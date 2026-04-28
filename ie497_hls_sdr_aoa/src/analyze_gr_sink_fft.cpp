#include "gr_complex_sink_reader.h"
#include "fft.h"
#include <iostream>
#include <vector>
#include <algorithm>
#include <cmath>
#include <complex>
#include <stdexcept>

void findTopFFTBins(const std::vector<std::complex<float>>& fftData, float sampleRate, size_t fftSize, const std::string& channel) {
    std::vector<std::pair<size_t, float>> magnitudes;

    for (size_t i = 0; i < fftSize; ++i) {
        float magnitude = std::abs(fftData[i]);
        magnitudes.emplace_back(i, magnitude);
    }

    std::sort(magnitudes.begin(), magnitudes.end(), [](const auto& a, const auto& b) {
        return a.second > b.second;
    });

    std::cout << "Top 5 FFT Peaks for " << channel << ":" << std::endl;
    for (size_t i = 0; i < 5 && i < magnitudes.size(); ++i) {
        size_t bin = magnitudes[i].first;
        float freqOffset = (static_cast<float>(bin) / fftSize) * sampleRate;
        if (bin > fftSize / 2) {
            freqOffset -= sampleRate;
        }
        std::cout << "  Bin: " << bin << ", Magnitude: " << magnitudes[i].second << ", Frequency Offset: " << freqOffset << " Hz" << std::endl;
    }
}

int main(int argc, char* argv[]) {
    if (argc < 3) {
        std::cerr << "Usage: " << argv[0] << " <file_path> <sample_rate_hz>" << std::endl;
        return 1;
    }

    std::string filePath = argv[1];
    float sampleRate = std::stof(argv[2]);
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

        // Analyze FFT results
        findTopFFTBins(rx0_fft, sampleRate, 8192, "RX0");
        findTopFFTBins(rx1_fft, sampleRate, 8192, "RX1");

        // Calculate average power
        float rx0Power = 0.0f;
        float rx1Power = 0.0f;

        for (const auto& sample : rx0) {
            rx0Power += std::norm(sample);
        }
        for (const auto& sample : rx1) {
            rx1Power += std::norm(sample);
        }

        rx0Power /= rx0.size();
        rx1Power /= rx1.size();

        std::cout << "Average Power RX0: " << rx0Power << std::endl;
        std::cout << "Average Power RX1: " << rx1Power << std::endl;

    } catch (const std::exception& e) {
        std::cerr << "Error: " << e.what() << std::endl;
        return 1;
    }

    return 0;
}
