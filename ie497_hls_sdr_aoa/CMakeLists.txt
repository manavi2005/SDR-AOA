cmake_minimum_required(VERSION 3.10)
project(ie497_hls_sdr_aoa CXX)

set(CMAKE_CXX_STANDARD 14)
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
