import os
import pandas as pd
import matplotlib.pyplot as plt

# Input and output paths
input_csv = "../output/multistation_aoa_calibrated.csv"
output_dir = "../output/plots/"

# Ensure the output directory exists
os.makedirs(output_dir, exist_ok=True)

# Load the CSV file
data = pd.read_csv(input_csv)
print(f"Loaded {len(data)} rows from {input_csv}")

# Plot 1: dphi_calibrated_deg vs time_sec for each station_rank
plt.figure()
for rank, group in data.groupby("station_rank"):
    plt.plot(group["time_sec"], group["dphi_calibrated_deg"], label=f"Rank {rank}")
plt.xlabel("Time (s)")
plt.ylabel("Calibrated Phase Difference (deg)")
plt.title("Calibrated Phase Difference vs Time")
plt.legend()
plt.grid()
plt.savefig(os.path.join(output_dir, "dphi_calibrated_over_time.png"))
plt.close()

# Plot 2: theta_calibrated_deg vs time_sec for each station_rank
plt.figure()
for rank, group in data.groupby("station_rank"):
    group = group.dropna(subset=["theta_calibrated_deg"])
    plt.plot(group["time_sec"], group["theta_calibrated_deg"], label=f"Rank {rank}")
plt.xlabel("Time (s)")
plt.ylabel("Calibrated AoA (deg)")
plt.title("Calibrated Angle of Arrival vs Time")
plt.legend()
plt.grid()
plt.savefig(os.path.join(output_dir, "theta_calibrated_over_time.png"))
plt.close()

# Plot 3: station_freq_mhz vs time_sec for each station_rank
plt.figure()
for rank, group in data.groupby("station_rank"):
    avg_freq = group["station_freq_mhz"].mean()
    plt.plot(group["time_sec"], group["station_freq_mhz"], label=f"Rank {rank} ({avg_freq:.2f} MHz)")
plt.xlabel("Time (s)")
plt.ylabel("Station Frequency (MHz)")
plt.title("Station Frequency vs Time")
plt.legend()
plt.grid()
plt.savefig(os.path.join(output_dir, "station_frequency_over_time.png"))
plt.close()

# Plot 4: mag_rx0 and mag_rx1 vs time_sec for station_rank 1
plt.figure()
rank1_data = data[data["station_rank"] == 1]
plt.plot(rank1_data["time_sec"], rank1_data["mag_rx0"], label="RX0 Magnitude")
plt.plot(rank1_data["time_sec"], rank1_data["mag_rx1"], label="RX1 Magnitude")
plt.xlabel("Time (s)")
plt.ylabel("Magnitude")
plt.title("Rank 1 Magnitudes vs Time")
plt.legend()
plt.grid()
plt.savefig(os.path.join(output_dir, "rank1_magnitude_over_time.png"))
plt.close()
