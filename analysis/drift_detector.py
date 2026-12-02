"""Detect shifts in reflectance readings."""

import time
import numpy as np
from collections import deque


_MAD_TO_STD = 1.4826


class RobustBaseline:
    """Track the baseline while excluding events."""

    def __init__(self, window=200, k_in=1.8, k_out=0.5, hold_ms=200):
        self.window = window
        self.k_in = k_in
        self.k_out = k_out
        self.hold_ms = hold_ms
        self._buf = deque(maxlen=window)
        self._frozen = False
        self._stable_since = None
        self.baseline = 0.0
        self.std = 1.0

    def update(self, value, now=None):
        """Process one sample; return (baseline, std, in_event)."""
        if now is None:
            now = time.time()

        bootstrap = min(50, self.window)
        if len(self._buf) < bootstrap:
            self._buf.append(value)
            self._recompute()
            return self.baseline, self.std, False

        z = abs(value - self.baseline) / max(self.std, 1.0)

        if self._frozen:
            if z < self.k_out:
                if self._stable_since is None:
                    self._stable_since = now
                elif (now - self._stable_since) * 1000.0 >= self.hold_ms:
                    self._frozen = False
                    self._stable_since = None
            else:
                self._stable_since = None
            return self.baseline, self.std, True

        if z >= self.k_in:
            self._frozen = True
            self._stable_since = None
            return self.baseline, self.std, True

        self._buf.append(value)
        self._recompute()
        return self.baseline, self.std, False

    def _recompute(self):
        arr = np.fromiter(self._buf, dtype=float)
        med = float(np.median(arr))
        mad = float(np.median(np.abs(arr - med)))
        self.baseline = med
        self.std = max(_MAD_TO_STD * mad, 1.0)

    def reset(self):
        self._buf.clear()
        self._frozen = False
        self._stable_since = None
        self.baseline = 0.0
        self.std = 1.0


def compute_robust_baseline(rpr, dt, window=200, k_in=1.8, k_out=0.5,
                             hold_ms=200):
    """Calculate baseline and noise estimates for a recording."""
    rpr = np.asarray(rpr, dtype=float)
    n = len(rpr)
    baseline = np.empty(n)
    std = np.empty(n)
    in_event = np.zeros(n, dtype=bool)
    buf = deque(maxlen=window)
    frozen = False
    stable_since_idx = None
    hold_samples = max(1, int((hold_ms / 1000.0) / max(dt, 1e-6)))
    bootstrap = min(50, window, n)

    def _stats():
        if len(buf) < 2:
            return (float(buf[0]) if buf else 0.0), 1.0
        arr = np.fromiter(buf, dtype=float)
        med = float(np.median(arr))
        mad = float(np.median(np.abs(arr - med)))
        return med, max(_MAD_TO_STD * mad, 1.0)

    for i in range(bootstrap):
        buf.append(rpr[i])
        med, s = _stats()
        baseline[i], std[i] = med, s

    for i in range(bootstrap, n):
        prev_b, prev_s = baseline[i - 1], std[i - 1]
        z = abs(rpr[i] - prev_b) / max(prev_s, 1.0)

        if frozen:
            in_event[i] = True
            if z < k_out:
                if stable_since_idx is None:
                    stable_since_idx = i
                elif (i - stable_since_idx) >= hold_samples:
                    frozen = False
                    stable_since_idx = None
            else:
                stable_since_idx = None
        else:
            if z >= k_in:
                frozen = True
                stable_since_idx = None
                in_event[i] = True
            else:
                buf.append(rpr[i])

        med, s = _stats()
        baseline[i], std[i] = med, s

    return baseline, std, in_event


class DriftDetector:
    """Detect frame shifts from reflectance readings."""

    def __init__(self, baseline_window=200, shift_threshold_sigma=3.0,
                 drift_threshold_sigma=float('inf'), cooldown_samples=100,
                 poll_rate_hz=20, confirmation_window_ms=400,
                 blink_sigma=1.8, recovery_sigma=0.5, recovery_hold_ms=200):
        self.baseline_window = baseline_window
        self.shift_threshold_sigma = shift_threshold_sigma
        self.drift_threshold_sigma = drift_threshold_sigma
        self.cooldown_samples = cooldown_samples
        self.poll_rate_hz = poll_rate_hz
        self.confirmation_window_s = confirmation_window_ms / 1000.0

        self._baseline = RobustBaseline(window=baseline_window,
                                        k_in=blink_sigma,
                                        k_out=recovery_sigma,
                                        hold_ms=recovery_hold_ms)
        self.calibrated = False

        self.cooldown_counter = cooldown_samples  # allow immediate first detection
        self.last_delta = 0.0
        self.last_normalized = 0.0
        self.shift_count = 0

        self._pending_shift = False
        self._pending_start_time = 0.0
        self._pending_delta = 0.0
        self._pre_shift_baseline = 0.0

    @property
    def baseline(self):
        return self._baseline.baseline

    @property
    def std(self):
        return self._baseline.std

    @property
    def window(self):
        return self._baseline._buf

    def update(self, rpr_value):
        """Process one RPR-220 reading."""
        baseline, std, in_event = self._baseline.update(rpr_value)

        if len(self._baseline._buf) < min(50, self.baseline_window) and not in_event:
            return False

        if not self.calibrated:
            self.calibrated = True
            return False

        self.cooldown_counter += 1

        if self._pending_shift:
            elapsed = time.time() - self._pending_start_time
            if elapsed >= self.confirmation_window_s:
                current_delta = rpr_value - self._pre_shift_baseline
                if abs(current_delta) > self.shift_threshold_sigma * std * 0.5:
                    self._pending_shift = False
                    self.last_delta = self._pending_delta
                    self.last_normalized = abs(self._pending_delta) / max(std, 0.1)
                    self.shift_count += 1
                    self.cooldown_counter = 0
                    return True
                else:
                    self._pending_shift = False
                    return False

        delta = rpr_value - baseline
        if self.cooldown_counter >= self.cooldown_samples and not self._pending_shift:
            normalized = abs(delta) / max(std, 0.1)
            if normalized >= self.shift_threshold_sigma:
                self._pending_shift = True
                self._pending_start_time = time.time()
                self._pending_delta = delta
                self._pre_shift_baseline = baseline
                return False

        return False

    def estimate_shift_magnitude(self):
        """Return the magnitude of the last detected shift."""
        return self.last_delta, self.last_normalized

    def reset(self):
        """Reset detector state."""
        self._baseline.reset()
        self.calibrated = False
        self.cooldown_counter = self.cooldown_samples
        self._pending_shift = False
        self.shift_count = 0
