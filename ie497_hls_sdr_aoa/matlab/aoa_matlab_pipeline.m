% aoa_matlab_pipeline.m
% Full MATLAB AoA debug pipeline:
% load IQ -> parse RX0/RX1 -> isolate station -> chunk correlation -> phase -> AoA

clear; clc; close all;

%% USER CONFIG
iq_file = 'data/sample.sink';

center_freq_hz = 95.5e6;      % SDR center frequency from GNU Radio
sample_rate_hz = 5e6;         % LimeSDR sample rate from GNU Radio
antenna_spacing_m = 32.75 * 0.0254;  % inches -> meters

% Station offset from waterfall, normalized cycles/sample
% Earlier we used f0 = 0.05 in normalized frequency.
f0_norm = 0.05;

% Filter bandwidth, normalized cycles/sample
bw_norm = 0.005;

chunk_len = 65536;
score_threshold = 8;

%% LOAD RAW IQ
fid = fopen(iq_file, 'rb');
if fid < 0
    error('Could not open IQ file: %s', iq_file);
end

raw = fread(fid, 'float32');
fclose(fid);

fprintf('Loaded %d float32 values\n', length(raw));

%% PARSE 2-CHANNEL INTERLEAVED IQ
% Format assumed:
% rx0_I, rx0_Q, rx1_I, rx1_Q, rx0_I, rx0_Q, rx1_I, rx1_Q, ...

rx0 = raw(1:4:end) + 1j * raw(2:4:end);
rx1 = raw(3:4:end) + 1j * raw(4:4:end);

Nmin = min(length(rx0), length(rx1));
rx0 = rx0(1:Nmin);
rx1 = rx1(1:Nmin);

fprintf('RX0 samples: %d\n', length(rx0));
fprintf('RX1 samples: %d\n', length(rx1));

%% QUICK FFT CHECK
Nfft = 2^16;

spec0 = fftshift(abs(fft(rx0(1:Nfft))));
spec1 = fftshift(abs(fft(rx1(1:Nfft))));

figure;
plot(spec0);
hold on;
plot(spec1);
legend('RX0','RX1');
title('Raw RX0 vs RX1 FFT');
xlabel('FFT bin');
ylabel('Magnitude');

%% ISOLATE ONE STATION
n = (0:length(rx0)-1).';

shift = exp(-1j * 2*pi*f0_norm*n);

rx0_shift = rx0 .* shift;
rx1_shift = rx1 .* shift;

rx0_filt = lowpass(rx0_shift, bw_norm, 1);
rx1_filt = lowpass(rx1_shift, bw_norm, 1);

%% VERIFY FILTERED STATION
spec0_f = fftshift(abs(fft(rx0_filt(1:Nfft))));
spec1_f = fftshift(abs(fft(rx1_filt(1:Nfft))));

figure;
plot(spec0_f);
hold on;
plot(spec1_f);
legend('RX0 filtered','RX1 filtered');
title('Filtered RX0 vs RX1');
xlabel('FFT bin');
ylabel('Magnitude');

%% CHUNK-WISE CORRELATION
num_chunks = floor(length(rx0_filt) / chunk_len);

phases = zeros(num_chunks, 1);
scores = zeros(num_chunks, 1);

for k = 1:num_chunks
    idx1 = (k-1)*chunk_len + 1;
    idx2 = k*chunk_len;

    x0 = rx0_filt(idx1:idx2);
    x1 = rx1_filt(idx1:idx2);

    c = sum(x0 .* conj(x1));

    phases(k) = angle(c);
    scores(k) = abs(c);
end

figure;
plot(scores, '.-');
title('Chunk-wise Correlation Strength');
xlabel('Chunk');
ylabel('Score');

figure;
plot(phases, '.-');
title('Chunk-wise Phase');
xlabel('Chunk');
ylabel('Phase (rad)');

%% KEEP ONLY GOOD CHUNKS
good_idx = scores > score_threshold;
good_phases = phases(good_idx);
good_scores = scores(good_idx);

fprintf('Good chunks: %d / %d\n', sum(good_idx), num_chunks);

figure;
plot(good_phases, '.-');
title('Filtered Phase: Good Chunks Only');
xlabel('Good Chunk Index');
ylabel('Phase (rad)');

%% CIRCULAR MEAN PHASE
mean_phase = angle(mean(exp(1j * good_phases)));
std_phase = std(good_phases);

fprintf('Mean phase: %.6f rad\n', mean_phase);
fprintf('Std phase:  %.6f rad\n', std_phase);

%% PHASE TO AOA
c0 = 3e8;
lambda = c0 / center_freq_hz;

val = (lambda * mean_phase) / (2*pi*antenna_spacing_m);

fprintf('asin input value: %.6f\n', val);

if abs(val) > 1
    warning('asin input outside [-1,1]. AoA is physically invalid without calibration/wrapping.');
    val = max(min(val, 1), -1);
end

theta_rad = asin(val);
theta_deg = theta_rad * 180/pi;

fprintf('Estimated AoA: %.4f degrees\n', theta_deg);

%% SUMMARY
fprintf('\n===== SUMMARY =====\n');
fprintf('Center freq: %.3f MHz\n', center_freq_hz/1e6);
fprintf('Sample rate: %.3f MHz\n', sample_rate_hz/1e6);
fprintf('Antenna spacing: %.4f m\n', antenna_spacing_m);
fprintf('Station offset f0_norm: %.4f cycles/sample\n', f0_norm);
fprintf('Mean phase: %.6f rad\n', mean_phase);
fprintf('Std phase: %.6f rad\n', std_phase);
fprintf('AoA theta: %.4f deg\n', theta_deg);