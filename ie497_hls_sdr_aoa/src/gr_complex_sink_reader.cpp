#include "gr_complex_sink_reader.h"
#include <iostream>
#include <fstream>
#include <cmath>
#include <stdexcept>
#include <iomanip>

GRComplexSinkReader::GRComplexSinkReader(const std::string& filePath, size_t numSamplesToRead)
    : filePath(filePath), numSamplesToRead(numSamplesToRead), totalSamples(0), fileSize(0), rx0Power(0.0f), rx1Power(0.0f) {}

void GRComplexSinkReader::inspect() {
    readFile();
    printSummary();
}

void GRComplexSinkReader::readFile() {
    std::ifstream file(filePath, std::ios::binary | std::ios::ate);
    if (!file.is_open()) {
        throw std::runtime_error("Failed to open file: " + filePath);
    }

    fileSize = file.tellg();
    totalSamples = fileSize / (2 * sizeof(float) * 2); // 2 channels, each with float real and imag

    size_t samplesToRead = std::min(numSamplesToRead, totalSamples);
    rx0.reserve(samplesToRead / 2);
    rx1.reserve(samplesToRead / 2);

    file.seekg(0, std::ios::beg);

    for (size_t i = 0; i < samplesToRead; ++i) {
        float real, imag;
        file.read(reinterpret_cast<char*>(&real), sizeof(float));
        file.read(reinterpret_cast<char*>(&imag), sizeof(float));

        std::complex<float> sample(real, imag);

        if (i % 2 == 0) {
            rx0.push_back(sample);
            rx0Power += std::norm(sample);
        } else {
            rx1.push_back(sample);
            rx1Power += std::norm(sample);
        }
    }

    rx0Power /= rx0.size();
    rx1Power /= rx1.size();

    file.close();
}

void GRComplexSinkReader::printSummary() {
    std::cout << "File Path: " << filePath << std::endl;
    std::cout << "File Size: " << fileSize << " bytes (" << static_cast<float>(fileSize) / (1024 * 1024 * 1024) << " GB)" << std::endl;
    std::cout << "Total Complex Samples in Full File: " << totalSamples << std::endl;
    std::cout << "Estimated RX0/RX1 Sample Counts in Full File: " << totalSamples / 2 << std::endl;
    std::cout << "Number of Complex Samples Inspected: " << numSamplesToRead << std::endl;
    std::cout << "Number of RX0 Samples Inspected: " << rx0.size() << std::endl;
    std::cout << "Number of RX1 Samples Inspected: " << rx1.size() << std::endl;

    std::cout << "First 10 RX0 Samples: " << std::endl;
    for (size_t i = 0; i < std::min(rx0.size(), static_cast<size_t>(10)); ++i) {
        std::cout << "  " << rx0[i] << std::endl;
    }

    std::cout << "First 10 RX1 Samples: " << std::endl;
    for (size_t i = 0; i < std::min(rx1.size(), static_cast<size_t>(10)); ++i) {
        std::cout << "  " << rx1[i] << std::endl;
    }

    std::cout << "Average Power of Inspected RX0 Samples: " << rx0Power << std::endl;
    std::cout << "Average Power of Inspected RX1 Samples: " << rx1Power << std::endl;
}
