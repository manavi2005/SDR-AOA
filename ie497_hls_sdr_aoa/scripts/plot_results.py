import numpy as np
import matplotlib.pyplot as plt
import sys

def plot_fft_mag(ch, N):
    X = np.fft.fft(ch)
    mag = np.abs(X)
    plt.plot(mag[:N//2])
    plt.xlabel('Bin')
    plt.ylabel('Magnitude')
    plt.title('FFT Magnitude')
    plt.show()

def main():
    # Example: load from file or generate
    N = 1024
    k0 = 64
    dphi = 0.6
    noise = 0.01
    n = np.arange(N)
    ch1 = np.exp(1j * 2 * np.pi * k0 * n / N)
    ch2 = ch1 * np.exp(1j * dphi)
    ch1 += noise * (np.random.randn(N) + 1j * np.random.randn(N))
    plot_fft_mag(ch1, N)

if __name__ == "__main__":
    main()
