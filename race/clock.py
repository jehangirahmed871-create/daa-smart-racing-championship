"""Race time in seconds, with nanosecond resolution for event ties."""
from math import ceil, isfinite


def timestamp(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Time must be numeric")
    if not isfinite(value) or value < 0:
        raise ValueError("Time must be finite and non-negative")
    return round(value, 9)


def road_arrival(departure, duration):
    # Never arrive early and give the next road extra boosted distance.
    return timestamp(departure + ceil(duration * 1_000_000_000) / 1_000_000_000)
