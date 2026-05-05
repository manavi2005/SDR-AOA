import os
import pandas as pd
from pathlib import Path
import sys
import matplotlib.pyplot as plt

def main():
    # Define paths
    repo_root = Path(__file__).resolve().parents[1]
    input_csv = repo_root / 'output/multistation_aoa_calibrated.csv'
    output_dir = repo_root / 'output/plots'

    # Ensure output directory exists
    output_dir.mkdir(parents=True, exist_ok=True)

    # Check if input CSV exists
    if not input_csv.exists():
        print(f"Error: Input CSV file not found at {input_csv}")
        sys.exit(1)

    # Read CSV
    df = pd.read_csv(input_csv)

    # Convert numeric columns safely
    numeric_columns = [
        'time_sec', 'theta_calibrated_deg', 'score', 'mag_rx0', 'mag_rx1',
        'snapped_freq_mhz', 'dphi_calibrated_deg'
    ]
    for col in numeric_columns:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    # Drop rows with NaN theta_calibrated_deg for AoA plots
    aoa_df = df.dropna(subset=['theta_calibrated_deg'])

    # Clean up old plot files
    old_plots = [
        'station_detection_counts.png',
        'average_aoa_by_station.png',
        'signal_score_by_station.png',
        'metadata_status_counts.png',
        'high_confidence_mean_aoa_by_station.png'
    ]
    for plot in old_plots:
        plot_path = output_dir / plot
        if plot_path.exists():
            os.remove(plot_path)

    # Create trusted_df
    trusted_df = df[(df['metadata_found'] == 'YES') & (df['trusted_for_aoa'] == 'YES')]
    trusted_df = trusted_df[~trusted_df['station_id'].str.endswith('MHz')]

    # Create high_conf_df with updated filtering logic
    high_conf_df = pd.DataFrame()
    reasons = []

    for station_id, group in trusted_df.groupby('station_id'):
        valid_theta_count = group['theta_calibrated_deg'].notna().sum()
        theta_std = group['theta_calibrated_deg'].std()
        mean_score = group['score'].mean()
        mean_mag_rx0 = group['mag_rx0'].mean()

        if (
            valid_theta_count >= 3 and
            theta_std < 20 and
            (mean_score > 1e-5 or mean_mag_rx0 > 1.0)
        ):
            high_conf_df = pd.concat([high_conf_df, group])
        else:
            reasons.append(
                f"station_id={station_id}, valid_theta_count={valid_theta_count}, "
                f"theta_std={theta_std:.2f}, mean_score={mean_score:.2e}, "
                f"mean_mag_rx0={mean_mag_rx0:.2f}"
            )

    if high_conf_df.empty:
        print("No high-confidence stations found. Reasons:")
        for reason in reasons:
            print(reason)

    # Generate plots
    plot_theta_calibrated_over_time(trusted_df, output_dir)
    plot_dphi_calibrated_over_time(trusted_df, output_dir)
    plot_station_magnitude_over_time(trusted_df, output_dir)
    plot_station_frequency_over_time(trusted_df, output_dir)
    plot_high_confidence_aoa_by_station(high_conf_df, output_dir)

    # Generate concise summary
    generate_summary(df, trusted_df, high_conf_df, output_dir)

def plot_theta_calibrated_over_time(df, output_dir):
    plt.figure(figsize=(10, 6))
    for station_id, group in df.groupby('station_id'):
        plt.plot(group['time_sec'], group['theta_calibrated_deg'], label=station_id)

    plt.title('Calibrated AoA vs Time by Trusted Stations')
    plt.xlabel('Time (s)')
    plt.ylabel('Calibrated AoA (degrees)')
    plt.legend(loc='center left', bbox_to_anchor=(1, 0.5))
    plt.tight_layout()
    plt.savefig(output_dir / 'theta_calibrated_over_time.png')
    plt.close()

def plot_dphi_calibrated_over_time(df, output_dir):
    plt.figure(figsize=(10, 6))
    for station_id, group in df.groupby('station_id'):
        plt.plot(group['time_sec'], group['dphi_calibrated_deg'], label=station_id)

    plt.title('Calibrated Phase Difference vs Time by Trusted Stations')
    plt.xlabel('Time (s)')
    plt.ylabel('Calibrated Phase Difference (deg)')
    plt.legend(loc='center left', bbox_to_anchor=(1, 0.5))
    plt.tight_layout()
    plt.savefig(output_dir / 'dphi_calibrated_over_time.png')
    plt.close()

def plot_station_magnitude_over_time(df, output_dir):
    plt.figure(figsize=(10, 6))
    for station_id, group in df.groupby('station_id'):
        mean_magnitude = (group['mag_rx0'] + group['mag_rx1']) / 2
        plt.plot(group['time_sec'], mean_magnitude, label=station_id)

    plt.title('Signal Magnitude vs Time by Trusted Stations')
    plt.xlabel('Time (s)')
    plt.ylabel('Signal Magnitude')
    plt.legend(loc='center left', bbox_to_anchor=(1, 0.5))
    plt.tight_layout()
    plt.savefig(output_dir / 'rank1_magnitude_over_time.png')
    plt.close()

def plot_station_frequency_over_time(df, output_dir):
    plt.figure(figsize=(10, 6))
    for station_id, group in df.groupby('station_id'):
        plt.plot(group['time_sec'], group['snapped_freq_mhz'], label=station_id)

    plt.title('Snapped Station Frequency vs Time by Trusted Stations')
    plt.xlabel('Time (s)')
    plt.ylabel('Snapped Frequency (MHz)')
    plt.legend(loc='center left', bbox_to_anchor=(1, 0.5))
    plt.tight_layout()
    plt.savefig(output_dir / 'station_frequency_over_time.png')
    plt.close()

def plot_high_confidence_aoa_by_station(df, output_dir):
    plt.figure(figsize=(10, 6))
    for station_id, group in df.groupby('station_id'):
        plt.plot(group['time_sec'], group['theta_calibrated_deg'], label=station_id)

    plt.title('High-Confidence Calibrated AoA vs Time by Station')
    plt.xlabel('Time (s)')
    plt.ylabel('Calibrated AoA (degrees)')
    if not df.empty:
        plt.legend(loc='center left', bbox_to_anchor=(1, 0.5))
    plt.tight_layout()
    plt.savefig(output_dir / 'high_confidence_aoa_by_station.png')
    plt.close()

def generate_summary(df, trusted_df, high_conf_df, output_dir):
    summary = []
    summary.append(f"Total rows: {len(df)}")
    summary.append(f"Trusted station count: {trusted_df['station_id'].nunique()}")
    summary.append(f"Trusted station list: {', '.join(trusted_df['station_id'].unique())}")
    summary.append(f"High-confidence station count: {high_conf_df['station_id'].nunique()}")
    summary.append(f"High-confidence station list: {', '.join(high_conf_df['station_id'].unique())}")
    summary.append(f"Rows needing calibration: {(df['needs_calibration'].astype(str).str.upper() == 'YES').sum()}")
    summary.append("Trusted plots show all matched stations. High-confidence plot shows only stations passing stricter reliability filters.")

    # --- XSPEC diagnostics ---
    xspec_df = df[df["corr_samples_used"] > 0]

    summary.append(f"XSPEC-used rows: {len(xspec_df)}")
    summary.append(f"XSPEC valid theta rows: {xspec_df['theta_calibrated_deg'].notna().sum()}")

    if len(xspec_df) > 0:
        summary.append(f"XSPEC stations: {', '.join(sorted(xspec_df['station_id'].dropna().unique()))}")
    else:
        summary.append("XSPEC stations: NONE")


    summary_text = '\n'.join(summary)
    print(summary_text)

    with open(output_dir / 'aoa_summary.txt', 'w') as f:
        f.write(summary_text)

if __name__ == '__main__':
    main()
