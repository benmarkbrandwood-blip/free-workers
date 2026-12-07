import numpy as np


def find_peaks(signal, fs, min_height=None, min_distance_s=0.3):
    if min_height is None:
        min_height = np.mean(signal) + 0.5 * np.std(signal)
    min_distance = int(min_distance_s * fs)
    peaks = []
    i = 1
    while i < len(signal) - 1:
        if (signal[i] > min_height
                and signal[i] >= signal[i - 1]
                and signal[i] >= signal[i + 1]):
            peaks.append(i)
            i += min_distance
        else:
            i += 1
    return np.array(peaks)


def heart_rate_bpm(peaks, fs):
    if len(peaks) < 2:
        return 0.0
    rr_intervals = np.diff(peaks) / fs
    return 60.0 / np.mean(rr_intervals)


def synthetic_ecg(fs=500, duration_s=5, hr_bpm=72.0, noise_std=0.05):
    n = int(fs * duration_s)
    t = np.linspace(0, duration_s, n)
    beat_period = 60.0 / hr_bpm
    sig = np.zeros(n)
    for i in range(int(duration_s / beat_period) + 2):
        t0 = i * beat_period
        sig += np.exp(-0.5 * ((t - t0) / 0.02) ** 2)
        sig += 0.1 * np.exp(-0.5 * ((t - t0 - 0.08) / 0.04) ** 2)
        sig += -0.05 * np.exp(-0.5 * ((t - t0 - 0.12) / 0.03) ** 2)
    sig += np.random.default_rng(seed=42).normal(0, noise_std, n)
    return t, sig


def rr_variability(peaks, fs):
    if len(peaks) < 3:
        return 0.0
    rr = np.diff(peaks) / fs
    return float(np.std(rr))
