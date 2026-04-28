% visualize_aoa.m
% Reads the CSV output from the C++ frequency sweep and creates visualizations:
%   1. Two antenna positions
%   2. True source direction ray
%   3. Estimated AoA ray per carrier frequency
%   4. Error bar chart
%
% Usage:
%   1. Run: ./output/aoa_demo --sweep --csv output/sweep_results.csv
%   2. Then run this script in MATLAB: visualize_aoa

clear; clc; close all;

%% --- Load CSV ---
csv_file = '../output/sweep_results.csv';
if ~isfile(csv_file)
    error('CSV file not found: %s\nRun: ./output/aoa_demo --sweep --csv output/sweep_results.csv', csv_file);
end

T = readtable(csv_file);
disp('Loaded sweep results:');
disp(T);

n = height(T);
freq_labels = arrayfun(@(f) sprintf('%.0f MHz', f/1e6), T.f_carrier_hz, 'UniformOutput', false);

colors = lines(n);  % distinct colors per frequency

%% --- Figure 1: AoA Ray Diagram ---
% Shows antenna positions, true source direction, and estimated direction
figure('Name', 'AoA Ray Diagram', 'NumberTitle', 'off');
hold on; axis equal; grid on;

d = 0.15;  % antenna spacing in meters (must match C++ run)

% Antenna positions (on x-axis, centered at origin)
ant1 = [-d/2, 0];
ant2 = [ d/2, 0];

plot(ant1(1), ant1(2), 'ks', 'MarkerSize', 12, 'MarkerFaceColor', 'k');
plot(ant2(1), ant2(2), 'ks', 'MarkerSize', 12, 'MarkerFaceColor', 'k');
text(ant1(1), ant1(2)-0.05, 'Ant 1', 'HorizontalAlignment', 'center', 'FontSize', 9);
text(ant2(1), ant2(2)-0.05, 'Ant 2', 'HorizontalAlignment', 'center', 'FontSize', 9);

ray_len = 0.6;  % length of direction rays

% True AoA ray (same for all rows since same theta_true)
theta_true_rad = deg2rad(T.theta_true_deg(1));
% Rays are measured from broadside (perpendicular to antenna baseline = y-axis)
true_x = ray_len * sin(theta_true_rad);
true_y = ray_len * cos(theta_true_rad);
quiver(0, 0, true_x, true_y, 0, 'k', 'LineWidth', 2.5, 'MaxHeadSize', 0.5);
text(true_x*1.1, true_y*1.1, sprintf('True: %.1f°', T.theta_true_deg(1)), ...
    'FontSize', 10, 'FontWeight', 'bold');

% Estimated AoA rays per frequency
for i = 1:n
    theta_est_rad = deg2rad(T.theta_est_deg(i));
    est_x = ray_len * sin(theta_est_rad);
    est_y = ray_len * cos(theta_est_rad);
    quiver(0, 0, est_x, est_y, 0, 'Color', colors(i,:), ...
        'LineWidth', 1.5, 'LineStyle', '--', 'MaxHeadSize', 0.5);
    text(est_x*1.15, est_y*1.15, ...
        sprintf('%s\n%.2f°', freq_labels{i}, T.theta_est_deg(i)), ...
        'Color', colors(i,:), 'FontSize', 8);
end

xlabel('X (m)'); ylabel('Y (m)');
title('AoA Ray Diagram: True vs Estimated Direction');
legend(['True Direction', freq_labels'], 'Location', 'best');
xlim([-0.8, 0.8]); ylim([-0.2, 0.8]);

%% --- Figure 2: Error Bar Chart ---
figure('Name', 'AoA Estimation Error', 'NumberTitle', 'off');
bar(T.error_deg, 'FaceColor', [0.2 0.6 0.9]);
set(gca, 'XTickLabel', freq_labels, 'XTick', 1:n);
ylabel('Absolute Error (degrees)');
xlabel('Carrier Frequency');
title('AoA Estimation Error vs Carrier Frequency');
grid on;
for i = 1:n
    text(i, T.error_deg(i) + 0.005, sprintf('%.4f°', T.error_deg(i)), ...
        'HorizontalAlignment', 'center', 'FontSize', 9);
end

%% --- Figure 3: Phase Difference Comparison ---
figure('Name', 'Phase Difference', 'NumberTitle', 'off');
x = 1:n;
plot(x, T.dphi_true, 'ko-', 'LineWidth', 2, 'MarkerSize', 8, 'DisplayName', 'True \Delta\phi');
hold on;
plot(x, T.dphi_est, 'b^--', 'LineWidth', 2, 'MarkerSize', 8, 'DisplayName', 'Estimated \Delta\phi');
set(gca, 'XTick', x, 'XTickLabel', freq_labels);
ylabel('\Delta\phi (radians)');
xlabel('Carrier Frequency');
title('True vs Estimated Phase Difference');
legend('Location', 'best'); grid on;

disp('Done. Close figures when finished.');
