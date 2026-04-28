# SDR + AoA Project

## Project Overview
This project implements a two-channel FFT-based Angle of Arrival (AoA) estimator using C++ and HLS (High-Level Synthesis). It supports both CPU and FPGA flows, frequency sweep testing, and CSV output for MATLAB visualization. The project also integrates with RTL-SDR for real-time IQ data capture and processing.

## Folder Structure
```
ie497_hls_sdr_aoa/
├── build/               # Build directory for compiled binaries
├── data/                # Directory for input/output data files (e.g., IQ files)
│   └── shortcapture_100mHz.iq
├── hls/                 # HLS kernel and testbench files
├── output/              # Directory for generated executables
├── scripts/             # Scripts for visualization or automation
├── src/                 # Source code for the project
│   ├── fft.cpp/.h       # FFT implementation
│   ├── golden.cpp/.h    # Golden reference implementation
│   ├── signal_gen.cpp/.h # Signal generation utilities
│   ├── frequency_sweep.cpp/.h # Frequency sweep utilities
│   ├── iq_file_reader.cpp/.h  # IQ file reader
│   ├── live_fft_demo.cpp      # Demo for processing IQ files
│   ├── iq_fft_demo.cpp        # New demo for reading IQ files and detecting frequency
│   └── math_utils.cpp/.h      # Math utilities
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

## Why This Structure?
- **`data/`**: Centralized location for input/output files, making it easier to manage and share test data.
- **`src/`**: Contains all source code, keeping the project modular and organized.
- **`hls/`**: Dedicated folder for HLS kernel and testbench files, separating FPGA-specific code from CPU code.
- **`output/`**: Stores compiled executables, keeping the project root clean.
- **`scripts/`**: For any additional scripts, such as MATLAB visualization or automation tools.

This structure ensures clarity, maintainability, and scalability for future development.

# GNU Radio Replay Flowgraph for FM Audio Decode

### Overview
This project involves creating a GNU Radio Companion (GRC) flowgraph to decode FM audio from a dual-channel, interleaved complex64 file (`data/capture02.sink`). The goal was to replace the live SDR source with file playback, ensure only the RX0 path is enabled and functional, and guarantee compatibility with GNU Radio 3.10 on macOS.

### Final Working Configuration
The following configuration was successfully implemented:

1. **Input File**: `data/capture02.sink`
   - Sample rate: `15e6`
   - Data type: `complex64`
   - Repeat: `False`

2. **Throttle**:
   - Sample rate: `15e6`

3. **Stream Demux**:
   - Lengths: `(1, 1)`
   - Output 0: Connected to the decode path.
   - Output 1: Connected to a Null Sink.

4. **First Rational Resampler**:
   - Interpolation: `1`
   - Decimation: `25`

5. **WBFM Receive**:
   - Quadrature rate: `300k`
   - Audio decimation: `1`

6. **Second Rational Resampler**:
   - Interpolation: `48`
   - Decimation: `300`

7. **Audio Sink**:
   - Sample rate: `48 kHz`

### Challenges and Resolutions

#### Challenges Faced
1. **Missing Blocks in GRC**:
   - The initial flowgraph used outdated block IDs (`file_source`, `throttle`, `deinterleave`, `wbfm_receive`) that were not recognized by GNU Radio 3.10.
   - **Resolution**: Updated block IDs to modern equivalents:
     - `blocks_file_source` for File Source.
     - `blocks_throttle` for Throttle.
     - `blocks_stream_demux` for Stream Demux (replacing Deinterleave).
     - `analog_wfm_rcv` for WBFM Receive.

2. **Python Environment Issues**:
   - The virtual environment was using Python 3.13.7, which is incompatible with GNU Radio.
   - **Resolution**: Installed Python 3.10.12 using `pyenv` and created a new virtual environment (`gnuradio_env`). Installed required dependencies (`gnuradio`, `PyQt5`) in the new environment.

3. **ModuleNotFoundError for `gnuradio` and `qtgui`**:
   - The `gnuradio` module was not recognized, and the `qtgui` module was missing components.
   - **Resolution**: Reinstalled GNU Radio using Homebrew and ensured the `PYTHONPATH` was set to include the Homebrew Python path.

4. **Incomplete GNU Radio Installation**:
   - Rebuilding GNU Radio from source did not resolve the `qtgui` issue.
   - **Resolution**: Adjusted the flowgraph to avoid using `qtgui` and focused on audio playback.

### Lessons Learned
- Ensure compatibility between Python versions and GNU Radio.
- Use the correct block IDs for the GNU Radio version.
- Homebrew installations may not always include all components; consider alternative installation methods if issues persist.

### Installation Instructions

1. **Install Required Tools**:
   - Install Homebrew:
     ```bash
     /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
     ```
   - Install `pyenv` and `pyenv-virtualenv`:
     ```bash
     brew install pyenv pyenv-virtualenv
     ```
   - Install `ncurses`:
     ```bash
     brew install ncurses
     ```

2. **Set Up Python Environment**:
   - Install Python 3.10.12 using `pyenv`:
     ```bash
     pyenv install 3.10.12
     pyenv virtualenv 3.10.12 gnuradio_env
     pyenv activate gnuradio_env
     ```
   - Install required Python packages:
     ```bash
     pip install gnuradio PyQt5
     ```

3. **Install GNU Radio**:
   - Install GNU Radio using Homebrew:
     ```bash
     brew install gnuradio
     ```
   - If issues persist, rebuild GNU Radio from source:
     ```bash
     brew reinstall gnuradio --build-from-source
     ```

4. **Set Environment Variables**:
   - Add the following to your `~/.zshrc` file:
     ```bash
     export PYTHONPATH="/opt/homebrew/lib/python3.14/site-packages:$PYTHONPATH"
     ```
   - Reload the shell configuration:
     ```bash
     source ~/.zshrc
     ```

### How to Run
1. Activate the virtual environment:
   ```bash
   pyenv activate gnuradio_env
   ```

2. Run the Python script:
   ```bash
   python gnuradiofmtest01.py
   ```

3. Verify audio playback from the RX0 path.
