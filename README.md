# SDR + AoA Project

## Project Overview

This project implements a two-channel FFT-based Angle of Arrival (AoA) estimator using C++ and HLS. It is designed for both CPU-based validation and FPGA acceleration via HLS. The system demonstrates real-world RF signal processing by combining SDR data, DSP techniques, calibration, and metadata integration to perform reliable multi-source direction estimation.

## Updated Folder Structure
```
ie497_hls_sdr_aoa/
├── build/               # Build directory for compiled binaries
├── data/                # Directory for input/output data files
│   ├── chicago_fm_station_metadata.csv  # Metadata for FM stations
│   └── capture02.sink                   # Example SDR IQ data file
├── output/              # Directory for generated outputs
│   ├── multistation_aoa_calibrated.csv  # AoA results with metadata
│   └── plots/                           # Generated plots
├── scripts/             # Scripts for data processing and visualization
│   ├── build_chicago_stations.py        # Metadata scraping and merging
│   └── plot_multistation_aoa.py         # AoA plotting script
├── src/                 # Source code for the project
│   ├── analyze_multistation_aoa.cpp    # Multi-station AoA analysis
│   ├── fft.cpp/.h                      # FFT implementation
│   ├── iq_file_reader.cpp/.h           # IQ file reader
│   └── math_utils.cpp/.h               # Math utilities
├── CMakeLists.txt       # Build configuration
└── README.md            # Project documentation
```

## Features
1. **CPU Golden Reference**:
   - Implements a CPU-based AoA estimator for verification.
   - Includes FFT and signal generation utilities.

2. **HLS Kernel**:
   - High-Level Synthesis (HLS) kernel for FPGA implementation.
   - Configurable for carrier frequency and antenna spacing.

3. **Frequency Sweep**:
   - Generates synthetic IQ data for multiple carrier frequencies.
   - Outputs results to CSV for MATLAB visualization.

4. **RTL-SDR Integration**:
   - Captures real RF IQ data using RTL-SDR.
   - Processes IQ data to detect the strongest frequency component.

## Steps to Set Up and Run the Project

### 1. Clone the Repository
```bash
git clone <repository-url>
cd ie497_hls_sdr_aoa
```

### 2. Build the Project
```bash
mkdir -p build
cd build
cmake ..
cmake --build .
```

### 3. Capture IQ Data with RTL-SDR
Run the following command on your VM to capture IQ data:
```bash
timeout 3 rtl_sdr -d 0 -f 100000000 -s 2048000 shortcapture_100mHz.iq
```
- Captures 3 seconds of RF data at 100 MHz with a sample rate of 2.048 MS/s.
- The output file will be saved as `shortcapture_100mHz.iq`.

### 4. Transfer the IQ File
Transfer the captured IQ file to your local machine:
```bash
scp user@hft02:/path/to/shortcapture_100mHz.iq /path/to/ie497_hls_sdr_aoa/data/
```

### 5. Run the Demos

#### Frequency Sweep Demo
```bash
./output/aoa_demo --sweep --csv data/sweep_results.csv
```
- Runs a frequency sweep and outputs results to a CSV file for MATLAB visualization.

#### Live FFT Demo
```bash
./output/live_fft_demo data/shortcapture_100mHz.iq 100000000 2048000
```
- Processes the IQ file, runs FFT, detects the strongest peak, and prints the estimated frequency.

#### IQ FFT Demo
```bash
./output/iq_fft_demo data/shortcapture_100mHz.iq 100000000 2048000
```
- Reads the IQ file, converts unsigned 8-bit interleaved IQ data into `std::complex<float>`, runs FFT, detects the strongest peak, and prints the estimated frequency.

#### analyze_gr_sink_fft

This utility analyzes a GNU Radio `.sink` file and performs FFT analysis on the RX0 and RX1 channels.

##### Usage
```
./output/analyze_gr_sink_fft <file_path> <sample_rate_hz>
```

- `<file_path>`: Path to the `.sink` file to analyze.
- `<sample_rate_hz>`: Sample rate in Hz.

##### Functionality
1. Reads the first 1,000,000 complex samples from the specified `.sink` file.
2. Splits the interleaved samples into RX0 and RX1 channels.
3. Takes the first 8192 samples from each channel.
4. Runs FFT on RX0 and RX1 samples using the existing `fft_inplace` function.
5. Finds the top 5 FFT peak bins for each channel by magnitude.
6. Converts the bins to frequency offsets using the provided sample rate and FFT length.
7. Prints the following:
   - RX0 top 5 bins, magnitudes, and frequency offsets.
   - RX1 top 5 bins, magnitudes, and frequency offsets.
   - Average power of RX0 and RX1 samples.

##### Example
```
./output/analyze_gr_sink_fft data/capture02.sink 1000000
```
This will analyze the file `data/capture02.sink` with a sample rate of 1 MHz.

### analyze_gr_sink_phase

This utility analyzes a GNU Radio `.sink` file to compute the phase difference between RX0 and RX1 channels.

#### Usage
```
./output/analyze_gr_sink_phase <file_path> <sample_rate_hz> [<rf_center_hz> <antenna_spacing_m>]
```

- `<file_path>`: Path to the `.sink` file to analyze.
- `<sample_rate_hz>`: Sample rate in Hz.
- `<rf_center_hz>` (optional): RF carrier frequency in Hz.
- `<antenna_spacing_m>` (optional): Distance between antennas in meters.

#### Functionality
1. Reads the first 1,000,000 complex samples from the specified `.sink` file.
2. Splits the interleaved samples into RX0 and RX1 channels.
3. Takes the first 8192 samples from each channel.
4. Runs FFT on RX0 and RX1 samples using the existing `fft_inplace` function.
5. Finds the strongest shared peak bin (excluding DC and first few bins).
6. Computes the phase difference (`dphi`) between RX0 and RX1 at the peak bin.
7. Prints:
   - FFT length
   - Peak bin
   - Frequency offset
   - RX0 magnitude at peak
   - RX1 magnitude at peak
   - Phase of RX0 (phi0)
   - Phase of RX1 (phi1)
   - Phase difference (dphi) in radians and degrees

8. Optionally estimates AoA if RF carrier frequency and antenna spacing are provided:
   - Computes wavelength (`lambda = c / rf_center_hz`).
   - Computes AoA using `theta = asin((dphi * lambda) / (2 * pi * antenna_spacing_m))`.

#### Example
```
./output/analyze_gr_sink_phase data/capture02.sink 1000000
```
This will analyze the file `data/capture02.sink` with a sample rate of 1 MHz and print the phase difference.

```
./output/analyze_gr_sink_phase data/capture02.sink 1000000 2.4e9 0.1
```
This will additionally estimate the AoA using an RF carrier frequency of 2.4 GHz and an antenna spacing of 0.1 meters.

## AoA Estimation Formula

Angle of Arrival is computed using the phase difference between two spatially separated receivers:

θ = asin((Δφ · λ) / (2πd))

Where:
- Δφ = phase difference between RX0 and RX1
- λ = wavelength (c / frequency)
- d = antenna spacing

This relationship enables conversion from phase delay to physical direction.

## Metadata Sources

The project integrates real-world FM station metadata to enhance AoA analysis. Metadata is scraped and merged from the following sources:
- **RadioLineup**: Primary source for station frequencies and callsigns.
- **WorldRadioMap**: Provides additional station details.

### Metadata Processing
- **Script**: `build_chicago_stations.py`
- **Functionality**:
  - Scrapes station data from RadioLineup and WorldRadioMap.
  - Deduplicates and merges rows by FM frequency, preferring RadioLineup when available.
  - Cleans and validates callsigns, rejecting translators and fake rows.
  - Outputs a robust metadata CSV: `data/chicago_fm_station_metadata.csv`.

### Why Metadata Matters
- **Station Identification**: Matches detected frequencies to real stations.
- **Filtering**: Ensures only valid stations are used for AoA.
- **Visualization**: Enables station-aware plots with meaningful labels.

## Commands Used
1. **Capture IQ Data**:
   ```bash
   timeout 3 rtl_sdr -d 0 -f 100000000 -s 2048000 shortcapture_100mHz.iq
   ```

2. **Build the Project**:
   ```bash
   mkdir -p build
   cd build
   cmake ..
   cmake --build .
   ```

3. **Run the Demos**:
   - Frequency Sweep:
     ```bash
     ./output/aoa_demo --sweep --csv data/sweep_results.csv
     ```
   - Live FFT:
     ```bash
     ./output/live_fft_demo data/shortcapture_100mHz.iq 100000000 2048000
     ```
   - IQ FFT:
     ```bash
     ./output/iq_fft_demo data/shortcapture_100mHz.iq 100000000 2048000
     ```
   - Analyze GNU Radio Sink FFT:
     ```bash
     ./output/analyze_gr_sink_fft data/capture02.sink 1000000
     ```
   - Analyze GNU Radio Sink Phase:
     ```bash
     ./output/analyze_gr_sink_phase data/capture02.sink 1000000
     ```
     ```bash
     ./output/analyze_gr_sink_phase data/capture02.sink 1000000 2.4e9 0.1
     ```

## Quick Start

```bash
mkdir -p build && cd build
cmake ..
cmake --build .

../output/analyze_multistation_aoa ../data/capture02.sink 15000000 95500000 0.5 100 10

cd ../scripts
python plot_multistation_aoa.py
```

## End-to-End Pipeline

The multi-station AoA estimation pipeline processes SDR IQ data through the following steps:

1. **.sink IQ Input**: Raw IQ data captured from SDR hardware.
2. **FFT**: Converts time-domain signals to the frequency domain to separate stations.
3. **Peak Detection**: Identifies candidate FM stations based on spectral peaks.
4. **Frequency Snapping**: Matches detected peaks to known FM frequencies.
5. **Metadata Matching**: Associates stations with real-world metadata (callsigns, frequencies, etc.).
6. **Phase Difference Calculation**: Computes Δφ between two receivers to estimate direction.
7. **Calibration**: Applies bias correction to account for hardware offsets.
8. **AoA Estimation**: Converts phase differences to angles of arrival.
9. **Filtering**: Removes noisy or unreliable stations to ensure stable results.

### Why Each Step Matters
- **FFT**: Separates stations in the frequency domain.
- **Metadata Matching**: Ensures detected stations are real and trustworthy.
- **Phase Difference**: Extracts directional information from signal delays.
- **Calibration**: Corrects hardware-induced phase offsets.
- **Filtering**: Removes weak/noisy signals for reliable AoA estimates.

## Run Multi-Station AoA (Main Pipeline)

```bash
cd build
../output/analyze_multistation_aoa ../data/capture02.sink 15000000 95500000 0.5 100 10
```

### Parameters
- **Sample Rate**: `15000000` (15 MSPS)
- **Center Frequency**: `95500000` (95.5 MHz)
- **Detection Threshold**: `0.5` (minimum peak magnitude)
- **Window Limit**: `100` (windows processed from the capture)
- **Number of Stations Tracked**: `10`

Note: The value `100` is a tuning parameter used for detection/windowing behavior and does not directly represent the FFT length (which is larger internally).

## System Limitations

- AoA accuracy depends heavily on signal strength and SNR
- Multipath reflections can distort phase measurements
- Weak stations may appear in detection but fail filtering
- Metadata gaps (missing stations) can lead to unmatched frequencies

These limitations reflect real-world RF environments and motivate filtering and calibration steps.

## Future Improvements

- Integrate FCC or official datasets for more complete station metadata
- Improve multi-station tracking stability across time windows
- Add spatial visualization (map-based AoA plotting)
- Extend to real-time streaming AoA (instead of offline `.sink` files)
- Deploy HLS kernel on FPGA for real-time acceleration

## Technical Highlights

- Multi-source metadata fusion (RadioLineup + WorldRadioMap)
- Frequency-domain station separation using FFT
- Phase-based direction estimation using dual-channel SDR
- Calibration-aware AoA correction
- Signal-quality-based filtering pipeline
- Modular C++ design compatible with HLS (FPGA acceleration)

## Example Output

The pipeline produces:
- Per-station AoA estimates over time
- Calibrated phase differences
- Signal strength metrics
- Metadata-enriched station identification

Outputs are saved in:
output/multistation_aoa_calibrated.csv

## Key Observations

### Results
- Multiple stations are detected, but only a subset produce stable AoA.
- Strong signals result in stable angles, while weak signals are discarded.

### Example Insight
- **WCKL**: Consistently produces stable AoA (~55–62°) due to strong magnitude and low variance.

## Cleaned Plot Descriptions

### Time-Series Plots
- **AoA vs Time**: `theta_calibrated_over_time.png`
- **Phase Difference vs Time**: `dphi_calibrated_over_time.png`
- **Signal Magnitude vs Time**: `rank1_magnitude_over_time.png`
- **Frequency vs Time**: `station_frequency_over_time.png`
- **High-Confidence AoA vs Time**: `high_confidence_aoa_by_station.png`

## Legacy / Debug Utilities (Optional)

### Frequency Sweep Demo
```bash
./output/aoa_demo --sweep --csv data/sweep_results.csv
```
- Runs a frequency sweep and outputs results to a CSV file for MATLAB visualization.

### Live FFT Demo
```bash
./output/live_fft_demo data/shortcapture_100mHz.iq 100000000 2048000
```
- Processes the IQ file, runs FFT, detects the strongest peak, and prints the estimated frequency.

### IQ FFT Demo
```bash
./output/iq_fft_demo data/shortcapture_100mHz.iq 100000000 2048000
```
- Reads the IQ file, converts unsigned 8-bit interleaved IQ data into `std::complex<float>`, runs FFT, detects the strongest peak, and prints the estimated frequency.

## Appendix: GNU Radio Setup

This utility analyzes a GNU Radio `.sink` file and performs FFT analysis on the RX0 and RX1 channels.
