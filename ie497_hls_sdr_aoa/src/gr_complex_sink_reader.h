#ifndef GR_COMPLEX_SINK_READER_H
#define GR_COMPLEX_SINK_READER_H

#include <string>
#include <vector>
#include <complex>

class GRComplexSinkReader {
public:
    GRComplexSinkReader(const std::string& filePath, size_t numSamplesToRead = 1000000);
    void inspect();

    const std::vector<std::complex<float>>& getRx0() const { return rx0; }
    const std::vector<std::complex<float>>& getRx1() const { return rx1; }

private:
    std::string filePath;
    size_t numSamplesToRead;

    void readFile();
    void printSummary();

    std::vector<std::complex<float>> rx0;
    std::vector<std::complex<float>> rx1;
    size_t totalSamples;
    size_t fileSize;
    float rx0Power;
    float rx1Power;
};

#endif // GR_COMPLEX_SINK_READER_H
