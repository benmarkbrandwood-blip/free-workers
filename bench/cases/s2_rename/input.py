"""Signal processing utilities."""


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def normalise(value: float, lo: float, hi: float) -> float:
    return clamp((value - lo) / (hi - lo), 0.0, 1.0)


def apply_gain(samples: list[float], gain: float) -> list[float]:
    return [clamp(s * gain, -1.0, 1.0) for s in samples]


def mix(a: float, b: float, t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return a + (b - a) * t
