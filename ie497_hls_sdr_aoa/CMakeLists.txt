cmake_minimum_required(VERSION 3.10)
project(ie497_hls_sdr_aoa CXX)

# Ensure C++17 standard is used for compatibility with std::filesystem
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Output dir
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_SOURCE_DIR}/output)

# Main CPU demo
add_executable(aoa_demo
    src/main.cpp
    src/signal_gen.cpp
    src/fft.cpp
    src/math_utils.cpp
    src/golden.cpp
    src/frequency_sweep.cpp
)

target_include_directories(aoa_demo PRIVATE src hls)

# HLS testbench
add_executable(aoa_tb
    hls/tb_aoa.cpp
    hls/aoa_top.cpp
    src/fft.cpp
    src/math_utils.cpp
)

target_include_directories(aoa_tb PRIVATE hls src)

# Add live_fft_demo executable
add_executable(live_fft_demo
    src/live_fft_demo.cpp
    src/iq_file_reader.cpp
    src/fft.cpp
    src/math_utils.cpp
)

target_include_directories(live_fft_demo PRIVATE src hls)
# Link libraries if needed
# target_link_libraries(live_fft_demo <libraries>)

# Add iq_fft_demo executable
add_executable(iq_fft_demo
    src/iq_fft_demo.cpp
    src/iq_file_reader.cpp
    src/fft.cpp
    src/math_utils.cpp
)

# Include directories for iq_fft_demo
target_include_directories(iq_fft_demo PRIVATE src hls)

# Add target for inspect_gr_sink
add_executable(inspect_gr_sink src/inspect_gr_sink.cpp src/gr_complex_sink_reader.cpp)
target_include_directories(inspect_gr_sink PRIVATE src)
set_target_properties(inspect_gr_sink PROPERTIES RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/../output)

# Add target for analyze_gr_sink_fft
add_executable(analyze_gr_sink_fft src/analyze_gr_sink_fft.cpp src/gr_complex_sink_reader.cpp src/fft.cpp)
target_include_directories(analyze_gr_sink_fft PRIVATE src)
target_include_directories(analyze_gr_sink_fft PRIVATE hls)
set_target_properties(analyze_gr_sink_fft PROPERTIES RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/../output)

# Add target for analyze_gr_sink_phase
add_executable(analyze_gr_sink_phase src/analyze_gr_sink_phase.cpp src/gr_complex_sink_reader.cpp src/fft.cpp)
target_include_directories(analyze_gr_sink_phase PRIVATE src hls)
set_target_properties(analyze_gr_sink_phase PROPERTIES RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/../output)

# Add target for analyze_multistation_aoa
add_executable(analyze_multistation_aoa src/analyze_multistation_aoa.cpp src/fft.cpp)
target_include_directories(analyze_multistation_aoa PRIVATE src hls)

# Include directory for HLS headers
include_directories(hls)
