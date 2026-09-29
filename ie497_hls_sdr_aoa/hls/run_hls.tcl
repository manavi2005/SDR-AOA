# run_hls.tcl
# Run with:
#   vitis_hls -f run_hls.tcl

open_project aoa_hls_prj -reset
set_top aoa_top

add_files aoa_top.cpp
add_files ../src/math_utils.cpp
add_files ../src/fft.cpp
add_files -tb tb_aoa.cpp

open_solution sol1
set_part {xc7z020clg400-1}
create_clock -period 15 -name default

puts "Running C simulation..."
csim_design

puts "Running C synthesis..."
csynth_design

# Optional: enable only if your testbench supports RTL cosim cleanly
# puts "Running co-simulation..."
# cosim_design

exit