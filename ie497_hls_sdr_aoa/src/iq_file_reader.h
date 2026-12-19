#pragma once
#include <vector>
#include <complex>
#include <string>

// Reads interleaved unsigned 8-bit IQ data from a file and converts to std::complex<float>.
// Parameters:
// - filename: Path to the IQ file.
// - max_samples: Maximum number of samples to read.
// Returns:
// - A vector of std::complex<float> containing the IQ data.
std::vector<std::complex<float>> read_rtlsdr_iq_u8(const std::string& filename, size_t max_samples);

struct TwoChannelIq {
    std::vector<std::complex<float>> ch1;
    std::vector<std::complex<float>> ch2;
};

TwoChannelIq read_float32_two_channel(const std::string& filename);