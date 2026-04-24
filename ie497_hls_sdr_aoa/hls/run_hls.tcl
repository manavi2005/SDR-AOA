# Enhanced TCL script for Vitis HLS
# Open Vitis HLS and run:
#   source run_hls.tcl

# Variables for customization
set clock_period 10
set fpga_part {xc7z020clg400-1}

# Create and reset the project
open_project aoa_hls_prj -reset
set_top aoa_top

# Add source and testbench files
add_files aoa_top.cpp
add_files -tb tb_aoa.cpp

# Open solution and set FPGA part
open_solution sol1
set_part $fpga_part

# Create clock constraint
create_clock -period $clock_period -name default

# Run C simulation
puts "Running C simulation..."
csim_design
if {[catch {csim_design} result]} {
    puts "[ERROR] C simulation failed: $result"
    exit 1
}

# Run C synthesis
puts "Running C synthesis..."
csynth_design
if {[catch {csynth_design} result]} {
    puts "[ERROR] C synthesis failed: $result"
    exit 1
}

# (Optional) Run co-simulation
puts "Running co-simulation..."
if {[catch {cosim_design} result]} {
    puts "[WARNING] Co-simulation failed: $result"
} else {
    puts "Co-simulation completed successfully."
}

# End of script
