"""Wall-clock scheduling for cleanup and gate resource retry, without game input."""
from __future__ import annotations

import math


def cleanup_due(last_completed: float | None, now: float, interval_seconds: float) -> bool:
    if not math.isfinite(interval_seconds) or interval_seconds <= 0:
        raise ValueError("Invalid cleanup interval")
    if last_completed is None:
        return True
    if isinstance(last_completed, bool) or not isinstance(last_completed, (float, int)) or not math.isfinite(last_completed) or last_completed < 0:
        raise ValueError("Invalid last cleanup completion time")
    # Do not erase a saved completion time when the system clock moves backward.
    return now >= last_completed + interval_seconds


def gate_wait_until(progress: dict, now: float) -> float:
    value = progress.get("blue_gate_retry_at", 0)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError("Invalid blue gate retry time")
    return max(now, value)
