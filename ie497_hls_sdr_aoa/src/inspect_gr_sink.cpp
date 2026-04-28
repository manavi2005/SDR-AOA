#include "gr_complex_sink_reader.h"
#include <iostream>
#include <cstdlib>

int main(int argc, char* argv[]) {
    if (argc < 2) {
        std::cerr << "Usage: " << argv[0] << " <file_path> [num_samples]" << std::endl;
        return 1;
    }

    std::string filePath = argv[1];
    size_t numSamplesToRead = 1000000; // Default to 1,000,000 samples

    if (argc > 2) {
        numSamplesToRead = std::strtoull(argv[2], nullptr, 10);
    }

    try {
        GRComplexSinkReader reader(filePath, numSamplesToRead);
        reader.inspect();
    } catch (const std::exception& e) {
        std::cerr << "Error: " << e.what() << std::endl;
        return 1;
    }

    return 0;
}
