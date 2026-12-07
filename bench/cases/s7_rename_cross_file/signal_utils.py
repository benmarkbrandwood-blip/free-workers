"""signal_utils.py — sliding-window statistics for 1-D signals."""
from __future__ import annotations

import statistics
from typing import Sequence

__all__ = ["compute_moving_avg", "compute_std", "find_crossings"]


def compute_moving_avg(signal: Sequence[float], window: int) -> list[float]:
    """Return moving average using a window of `window` samples."""
    if window < 1:
        raise ValueError(f"window must be >= 1, got {window!r}")
    n = len(signal)
    out = []
    for i in range(n):
        start = max(0, i - window + 1)
        out.append(statistics.mean(signal[start : i + 1]))
    return out


def compute_std(signal: Sequence[float], window: int) -> list[float]:
    """Return rolling population standard deviation."""
    n = len(signal)
    out = []
    for i in range(n):
        start = max(0, i - window + 1)
        out.append(statistics.pstdev(list(signal[start : i + 1])))
    return out


def find_crossings(signal: Sequence[float], threshold: float) -> list[int]:
    """Return indices where signal crosses threshold upward."""
    return [i for i in range(1, len(signal)) if signal[i - 1] < threshold <= signal[i]]
