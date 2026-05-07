# SDR + AoA Project

## Project Overview

This project implements a two-channel FFT-based Angle of Arrival (AoA) estimator using C++ and HLS. It is designed for both CPU-based validation and FPGA acceleration via HLS. The system demonstrates real-world RF signal processing by combining SDR data, DSP techniques, calibration, and metadata integration to perform reliable multi-source direction estimation.

## Updated Folder Structure
```
ie497_hls_sdr_aoa/
├── build/               # Build directory for compiled binaries
├── data/                # Directory for input/output data files
│   ├── chicago_fm_station_metadata.csv  # Metadata for FM stations
│   ├── fmq.kml                          # Station/geographic metadata source file
│   ├── capture02.sink                   # Example SDR IQ data file
│   ├── sample.sink                      # Current two-channel raw IQ file used by MATLAB pipeline
│   └── shortcapture_100mHz.iq           # Short single-channel RTL-SDR capture
├── hls/                 # HLS/FPGA-oriented source area
├── matlab/              # MATLAB debugging and validation scripts
│   └── aoa_matlab_pipeline.m            # Raw IQ -> station isolation -> chunk correlation -> AoA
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

5. **MATLAB Raw IQ Debug Pipeline**:
   - Loads the raw two-channel GNU Radio `.sink` capture directly.
   - Splits RX0/RX1 interleaved IQ samples.
   - Isolates one station using frequency shifting and lowpass filtering.
   - Uses chunk-wise correlation instead of a single global peak so unstable/noisy chunks can be rejected.
   - Converts the stable mean phase difference into an AoA estimate.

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


## MATLAB Raw IQ AoA Debug Pipeline

A MATLAB validation path was added under `matlab/aoa_matlab_pipeline.m`. This script is separate from the C++ multi-station pipeline and is meant to directly inspect the raw SDR capture before too much processing changes the signal.

The C++ pipeline already performs station detection, metadata matching, phase extraction, calibration, and multi-station AoA estimation. However, the MATLAB script was added as a debugging/validation path because it is easier to visually inspect the raw IQ data, FFTs, filtered station signal, correlation strength, and phase stability in MATLAB.

The main reasoning is:

- AoA depends on the phase relationship between RX0 and RX1.
- If the raw IQ is processed too aggressively before phase extraction, the phase relationship can become less trustworthy.
- Looking at the raw two-channel IQ directly helps verify whether the signal is actually present and whether both receive channels see the same station.
- A single strongest correlation value can be misleading if only one chunk is clean or if noise dominates a section of the capture.
- Chunk-wise correlation gives a better view of phase stability over time.
- Filtering out low-score chunks avoids using weak/noisy regions in the AoA estimate.

### Input File Used

The current MATLAB script reads:

```matlab
iq_file = 'data/sample.sink';
```

The file is treated as raw two-channel interleaved float32 IQ data in this format:

```text
rx0_I, rx0_Q, rx1_I, rx1_Q, rx0_I, rx0_Q, rx1_I, rx1_Q, ...
```

This is why the parser separates the data as:

```matlab
rx0 = raw(1:4:end) + 1j * raw(2:4:end);
rx1 = raw(3:4:end) + 1j * raw(4:4:end);
```

### Current MATLAB Configuration

```matlab
center_freq_hz = 95.5e6;
sample_rate_hz = 5e6;
antenna_spacing_m = 32.75 * 0.0254;
f0_norm = 0.05;
bw_norm = 0.005;
chunk_len = 65536;
score_threshold = 8;
```

Meaning:

- `center_freq_hz = 95.5e6`: SDR center frequency is 95.5 MHz.
- `sample_rate_hz = 5e6`: capture sample rate is 5 MSPS.
- `antenna_spacing_m = 32.75 * 0.0254`: antenna spacing converted from inches to meters, approximately 0.8318 m.
- `f0_norm = 0.05`: normalized station offset selected from the spectrum/waterfall-style inspection.
- `bw_norm = 0.005`: lowpass bandwidth used after shifting the selected station to baseband.
- `chunk_len = 65536`: number of samples per correlation chunk.
- `score_threshold = 8`: minimum correlation score required for a chunk to be trusted.

### MATLAB Pipeline Steps

1. **Load raw IQ**
   - Opens `data/sample.sink` as binary float32 data.
   - Prints the number of float values loaded.

2. **Parse RX0/RX1**
   - Splits the interleaved capture into two complex streams.
   - RX0 and RX1 are trimmed to the same length.

3. **Raw FFT check**
   - Computes an FFT for RX0 and RX1.
   - Plots both spectra to verify that both channels contain comparable station content.

4. **Station isolation**
   - Multiplies both channels by a complex exponential to shift the selected station offset to baseband.
   - Applies a lowpass filter to isolate that station.

5. **Filtered FFT check**
   - Plots the filtered RX0 and RX1 spectra.
   - Confirms whether the selected station was actually isolated.

6. **Chunk-wise correlation**
   - Splits the filtered signal into chunks.
   - For each chunk, computes:

```matlab
c = sum(x0 .* conj(x1));
phases(k) = angle(c);
scores(k) = abs(c);
```

   - `angle(c)` gives the phase difference between RX0 and RX1 for that chunk.
   - `abs(c)` gives the strength/reliability of the correlation for that chunk.

7. **Good chunk filtering**
   - Keeps only chunks where:

```matlab
good_idx = scores > score_threshold;
```

   - This prevents low-quality chunks from affecting the final phase estimate.

8. **Circular mean phase**
   - Uses a circular mean instead of a normal arithmetic mean:

```matlab
mean_phase = angle(mean(exp(1j * good_phases)));
```

   - This matters because phase wraps around at `-pi` and `pi`.

9. **Phase to AoA conversion**
   - Converts the mean phase into an angle using:

```text
theta = asin((lambda * mean_phase) / (2 * pi * antenna_spacing_m))
```

   - If the asin input is outside `[-1, 1]`, the script warns that the result is physically invalid without calibration or phase wrapping.

### MATLAB Plots Generated

The MATLAB script generates the following debug plots:

- **Raw RX0 vs RX1 FFT**: verifies the original spectrum in both channels.
- **Filtered RX0 vs RX1**: verifies that the selected station was isolated.
- **Chunk-wise Correlation Strength**: shows which chunks are strong enough to trust.
- **Chunk-wise Phase**: shows the phase estimate per chunk.
- **Filtered Phase: Good Chunks Only**: shows only the phase values that passed the correlation threshold.

### Current MATLAB Run Summary

The current run loaded the raw `.sink` file successfully and produced a usable AoA estimate from the good chunks:

```text
Loaded 52428800 float32 values
RX0 samples: 13107200
RX1 samples: 13107200
Good chunks: 19 / 200
Mean phase: -0.494842 rad
Std phase: 0.021488 rad
asin input value: -0.297413
Estimated AoA: -17.3023 degrees
```

Expanded summary:

```text
Center freq: 95.500 MHz
Sample rate: 5.000 MHz
Antenna spacing: 0.8318 m
Station offset f0_norm: 0.0500 cycles/sample
Mean phase: -0.494842 rad
Std phase: 0.021488 rad
AoA theta: -17.3023 deg
```

### Interpretation of the MATLAB Result

The result is meaningful because the script found 19 strong chunks out of 200 total chunks. Those 19 chunks produced a very tight phase distribution with a standard deviation of approximately `0.0215 rad`, which means the trusted chunks were internally stable.

The estimated AoA from this isolated station was approximately:

```text
-17.3 degrees
```

This should be interpreted as a raw phase-based estimate from the current capture and selected station offset. It is useful for validation/debugging, but final direction accuracy still depends on calibration, antenna geometry, multipath, station identity, and whether the selected signal is actually the intended FM/HD station.

### Why Chunk Correlation Is Better Than One Global Correlation

Using one global correlation over the full capture can hide problems because the final value mixes clean signal regions, weak regions, silence/noise, and possible interference. Chunking makes the quality visible.

With chunking:

- Strong chunks can be selected.
- Weak chunks can be rejected.
- Phase stability can be checked visually.
- Bad sections of the capture do not dominate the final estimate.
- The standard deviation of good phases gives a sanity check for reliability.

This is why the MATLAB path uses `scores > score_threshold` before computing the final mean phase.

### Relationship to the C++ Pipeline

The MATLAB pipeline does not replace the C++ implementation. It validates the raw signal behavior and helps debug whether the two-channel SDR capture contains enough clean phase information for AoA.

The C++ pipeline is still the main multi-station path:

- It detects multiple candidate stations.
- It associates them with station metadata.
- It computes phase/AoA over time.
- It applies calibration and filtering.
- It exports metadata-enriched results to CSV.

The MATLAB script is mainly a simpler single-station raw-IQ inspection path.

### How to Run the MATLAB Pipeline

From the project root, run:

```matlab
matlab/aoa_matlab_pipeline.m
```

or open the file in MATLAB and press **Run**.

Make sure the IQ file path inside the script points to the correct file:

```matlab
iq_file = 'data/sample.sink';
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
