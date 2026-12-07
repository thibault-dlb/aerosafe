"""Synthetic anomalies injected into real flights, and what rules R3 to R5 see in them.

No flight of the history is labelled, so detection is measured on anomalies of known nature and
size added to real trajectories.
"""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from dataset import Track

# Thresholds of migration 0022 (R3 m/s, R4 m/s², R5 °/s) and the speed under which R5 is silent.
R3, R4, R5, R5_MIN_SPEED = 30.0, 2.0, 5.0, 50.0


@dataclass(frozen=True)
class Scenario:
    name: str
    duration: int  # seconds the anomaly lasts
    apply: Callable[[Track, np.ndarray], Track]  # (track, seconds since the start) -> track


def _ramp(elapsed: np.ndarray, duration: float) -> np.ndarray:
    return np.clip(elapsed, 0, duration)


def _wave(elapsed: np.ndarray, duration: float, period: float) -> np.ndarray:
    active = (elapsed >= 0) & (elapsed <= duration)
    return np.where(active, np.sin(2 * np.pi * elapsed / period), 0.0)


def vertical(rate: float, duration: int) -> Scenario:
    name = f"{'climb' if rate > 0 else 'descent'} {abs(rate):g} m/s, {duration} s"
    return Scenario(
        name,
        duration,
        lambda t, e: Track(t.times, t.altitude + rate * _ramp(e, duration), t.speed, t.heading),
    )


def speed_change(acceleration: float, duration: int) -> Scenario:
    return Scenario(
        f"speed {acceleration:+g} m/s², {duration} s",
        duration,
        lambda t, e: Track(
            t.times,
            t.altitude,
            np.maximum(t.speed + acceleration * _ramp(e, duration), 0),
            t.heading,
        ),
    )


def turn(rate: float, duration: int) -> Scenario:
    return Scenario(
        f"turn {rate:g} °/s, {duration} s",
        duration,
        lambda t, e: Track(
            t.times, t.altitude, t.speed, (t.heading + rate * _ramp(e, duration)) % 360
        ),
    )


def zigzag(amplitude: float, duration: int = 240, period: int = 60) -> Scenario:
    return Scenario(
        f"zigzag ±{amplitude:g}°, {duration} s",
        duration,
        lambda t, e: Track(
            t.times,
            t.altitude,
            t.speed,
            (t.heading + amplitude * _wave(e, duration, period)) % 360,
        ),
    )


def porpoise(amplitude: float, duration: int = 240, period: int = 60) -> Scenario:
    return Scenario(
        f"altitude swings ±{amplitude:g} m, {duration} s",
        duration,
        lambda t, e: Track(
            t.times, t.altitude + amplitude * _wave(e, duration, period), t.speed, t.heading
        ),
    )


SCENARIOS = [
    vertical(-12, 60),
    vertical(-20, 60),
    vertical(-35, 60),
    vertical(20, 60),
    speed_change(-0.6, 60),
    speed_change(-1.5, 40),
    speed_change(-3.0, 30),
    speed_change(1.5, 40),
    turn(2.0, 90),
    turn(4.0, 60),
    turn(7.0, 30),
    turn(3.0, 240),
    zigzag(10),
    zigzag(25),
    porpoise(60),
    porpoise(200),
]


def rules_fire(track: Track, ends: np.ndarray) -> dict[str, np.ndarray]:
    """Whether each of R3, R4 and R5 triggers at each instant, as the engine computes them:
    the latest report against the nearest one at least 10 s back."""
    current = np.searchsorted(track.times, ends, side="right") - 1
    previous = np.searchsorted(track.times, track.times[current] - 10, side="right") - 1
    usable = previous >= 0
    previous = np.maximum(previous, 0)
    gap = track.times[current] - track.times[previous]
    usable &= (gap >= 10) & (gap <= 300)
    gap = np.where(gap > 0, gap, 1.0)
    angle = np.abs(track.heading[current] - track.heading[previous]) % 360
    angle = np.minimum(angle, 360 - angle)
    with np.errstate(invalid="ignore"):
        return {
            "R3": usable & (np.abs(track.altitude[current] - track.altitude[previous]) / gap > R3),
            "R4": usable & (np.abs(track.speed[current] - track.speed[previous]) / gap > R4),
            "R5": usable & (angle / gap > R5) & (track.speed[current] > R5_MIN_SPEED),
        }
