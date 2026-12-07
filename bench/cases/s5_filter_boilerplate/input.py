import numpy as np
from scipy import signal as _signal

FS = 500.0
NOTCH_FREQ = 50.0
BANDPASS_LOW = 0.5
BANDPASS_HIGH = 40.0


def notch_coeffs(freq=NOTCH_FREQ, q=30.0, fs=FS):
    w0 = freq / (fs / 2.0)
    return _signal.iirnotch(w0, q)


def bandpass_coeffs(low=BANDPASS_LOW, high=BANDPASS_HIGH, order=4, fs=FS):
    nyq = fs / 2.0
    return _signal.butter(order, [low / nyq, high / nyq], btype="band")


def apply_notch(x, fs=FS):
    b, a = notch_coeffs(fs=fs)
    return _signal.filtfilt(b, a, x)


def apply_bandpass(x, fs=FS):
    b, a = bandpass_coeffs(fs=fs)
    return _signal.filtfilt(b, a, x)


def filter_ecg(x, fs=FS):
    x = apply_notch(x, fs=fs)
    x = apply_bandpass(x, fs=fs)
    return x


def frequency_response(b, a, fs=FS, n=512):
    freqs, h = _signal.freqz(b, a, worN=n, fs=fs)
    return freqs, np.abs(h)
