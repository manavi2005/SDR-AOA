#include "iq_file_reader.h"
#include <fstream>
#include <iostream>
#include <stdexcept>

std::vector<std::complex<float>> read_rtlsdr_iq_u8(const std::string& filename, size_t max_samples) {
    std::ifstream file(filename, std::ios::binary);
    if (!file.is_open()) {
        throw std::runtime_error("Failed to open file: " + filename);
    }

    // Read the file into a buffer
    std::vector<unsigned char> buffer(max_samples * 2); // 2 bytes per sample (I and Q)
    file.read(reinterpret_cast<char*>(buffer.data()), buffer.size());
    size_t bytes_read = file.gcount();

    if (bytes_read % 2 != 0) {
        std::cerr << "Warning: Odd byte count in IQ file, ignoring last byte." << std::endl;
        --bytes_read;
    }

    size_t num_samples = bytes_read / 2;
    std::vector<std::complex<float>> iq_data;
    iq_data.reserve(num_samples);

    for (size_t i = 0; i < num_samples; ++i) {
        float I = (buffer[2 * i] - 127.5f) / 127.5f;
        float Q = (buffer[2 * i + 1] - 127.5f) / 127.5f;
        iq_data.emplace_back(I, Q);
    }

    return iq_data;
}
