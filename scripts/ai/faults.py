"""Labelled cases for the classifier of measurement errors, made from real flights.

No report of the history says whether it is wrong. Two kinds of change are therefore added to
real trajectories:
- measurement errors: spikes, jumps, bursts of noise, values that disagree with the movement,
  values stuck, and the wrong speed and heading a source starts with and corrects little by little;
- real manoeuvres: they start progressively, last, and the positions follow.

Slow aircraft (light aircraft, helicopters) get manoeuvres of their own size.
"""

from dataclasses import replace

import numpy as np
from dataset import Track

from services.anomaly.evidence import EARTH_RADIUS_M
from services.anomaly.model import AnomalyModel

FIELDS = ("times", "altitude", "speed", "heading", "latitude", "longitude")


def is_slow(track: Track) -> bool:
    return bool(np.nanmedian(track.speed) < AnomalyModel.LEARNT_SPEED)


def part(track: Track, keep: np.ndarray) -> Track:
    return Track(*(getattr(track, name)[keep] for name in FIELDS))


def moved(track: Track, speed: np.ndarray, heading: np.ndarray) -> Track:
    """The track flown with another speed and heading: the positions follow the change."""
    seconds = np.diff(track.times, prepend=track.times[0])

    def velocity(v: np.ndarray, h: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        v, h = np.nan_to_num(v), np.radians(np.nan_to_num(h))
        return v * np.cos(h), v * np.sin(h)

    north_new, east_new = velocity(speed, heading)
    north_old, east_old = velocity(track.speed, track.heading)
    north = np.cumsum((north_new - north_old) * seconds)
    east = np.cumsum((east_new - east_old) * seconds)
    latitude = track.latitude + np.degrees(north / EARTH_RADIUS_M)
    longitude = track.longitude + np.degrees(
        east / (EARTH_RADIUS_M * np.cos(np.radians(track.latitude)))
    )
    return replace(track, speed=speed, heading=heading, latitude=latitude, longitude=longitude)


def eased(elapsed: np.ndarray, rate: float, duration: float, onset: float) -> np.ndarray:
    """Change accumulated by a rate that builds up over `onset` seconds, holds, and fades."""
    seconds = np.arange(0.0, duration + 2 * onset + 1.0)
    profile = np.clip(np.minimum(seconds / onset, (duration + onset - seconds) / onset + 0), 0, 1)
    total = np.cumsum(profile) * rate
    return np.interp(elapsed, seconds, total, left=0.0, right=total[-1])


class Manoeuvres:
    """Real, possible changes of the flight of an aircraft, large enough to be noticed."""

    @staticmethod
    def apply(track: Track, start: float, rng: np.random.Generator) -> tuple[Track, float, str]:
        slow = is_slow(track)
        elapsed = track.times - start
        kind = rng.integers(3)
        duration = rng.uniform(20, 90)
        if kind == 0:
            rate = rng.choice([-1, 1]) * rng.uniform(*((3, 15) if slow else (15, 55)))
            altitude = track.altitude + eased(elapsed, rate, duration, rng.uniform(6, 20))
            return replace(track, altitude=altitude), duration, "manoeuvre"
        if kind == 1:
            rate = rng.choice([-1, 1]) * rng.uniform(*((0.5, 2.5) if slow else (1.2, 4.0)))
            length = min(duration, (40 if slow else 120) / abs(rate))
            change = eased(elapsed, rate, length, rng.uniform(4, 10))
            speed = np.maximum(track.speed + change, 20 if slow else 60)
            return moved(track, speed, track.heading), duration, "manoeuvre"
        rate = rng.choice([-1, 1]) * rng.uniform(*((3.0, 15.0) if slow else (2.5, 9.0)))
        change = eased(elapsed, rate, min(duration, 270 / abs(rate)), rng.uniform(4, 10))
        return moved(track, track.speed, (track.heading + change) % 360), duration, "manoeuvre"


class Faults:
    """Defects of the data. The positions do not follow: nothing moved."""

    @staticmethod
    def apply(track: Track, start: float, rng: np.random.Generator) -> tuple[Track, float, str]:
        family = rng.random()
        if family < 0.2:
            return (*Faults.acquisition(track, start, rng), "acquisition")
        if family < 0.3:
            return (*Faults.stuck(track, start, rng), "stuck")
        field = ["altitude", "speed", "heading"][rng.integers(3)]
        low = 60 if is_slow(track) else 150
        small, large = {"altitude": (low, 8000), "speed": (15, 150), "heading": (20, 180)}[field]
        size = rng.choice([-1, 1]) * np.exp(rng.uniform(np.log(small), np.log(large)))
        values = getattr(track, field).copy()
        first = int(np.searchsorted(track.times, start))
        kind = rng.integers(4)
        if kind == 0:  # a spike of one to three reports
            length = int(rng.integers(1, 4))
            values[first : first + length] += size
        elif kind == 1:  # a jump that lasts, and comes back later
            length = int(rng.integers(6, 40))
            values[first : first + length] += size
        elif kind == 2:  # a burst of noise
            length = int(rng.integers(3, 10))
            span = values[first : first + length]
            span += rng.uniform(-1, 1, len(span)) * abs(size)
        else:  # the value of another aircraft slips in, again and again
            length = int(rng.integers(6, 20))
            picked = rng.random(len(values[first : first + length])) < 0.5
            values[first : first + length][picked] += size
        if field == "heading":
            values %= 360
        elif field == "speed":
            values = np.maximum(values, 0)
        duration = float(track.times[min(first + length, len(values) - 1)] - start)
        return replace(track, **{field: values}), max(duration, 5.0), "jump"

    @staticmethod
    def acquisition(track: Track, start: float, rng: np.random.Generator) -> tuple[Track, float]:
        """A source starts to follow an aircraft with a wrong idea of its speed and heading: they
        are held a while, sometimes jump, then come back little by little. Often these are the
        first reports of the flight."""
        elapsed = track.times - start
        held = rng.uniform(0, 60)
        settle = rng.uniform(6, 25)  # seconds for what is left of the error to be divided by e
        error = np.where(elapsed < held, 1.0, np.exp(-np.maximum(elapsed - held, 0) / settle))
        error[elapsed < 0] = 0.0
        speed_off = rng.choice([-1, 1], p=[0.25, 0.75]) * np.exp(rng.uniform(*np.log([20, 220])))
        heading_off = rng.choice([-1, 1]) * rng.uniform(15, 180)
        speed = np.maximum(track.speed + speed_off * error, 0)
        heading = (track.heading + heading_off * error) % 360
        holding = np.flatnonzero((elapsed >= 0) & (elapsed < held))
        if len(holding):
            speed[holding], heading[holding] = speed[holding[0]], heading[holding[0]]
        after = np.flatnonzero(elapsed >= held)
        if len(after) and rng.random() < 0.4:  # one absurd value on the way back
            speed[after[0]] += rng.uniform(60, 220)
        changed = replace(track, speed=speed, heading=heading)
        if rng.random() < 0.6:
            changed = part(changed, changed.times >= start)
        return changed, float(held + 2 * settle)

    @staticmethod
    def stuck(track: Track, start: float, rng: np.random.Generator) -> tuple[Track, float]:
        """The speed and the heading stay on one wrong value while the aircraft goes on."""
        length = rng.uniform(20, 90)
        stuck = np.flatnonzero((track.times >= start) & (track.times < start + length))
        speed, heading = track.speed.copy(), track.heading.copy()
        if len(stuck):
            offset = rng.choice([-1, 1]) * np.exp(rng.uniform(*np.log([15, 150])))
            speed[stuck] = max(speed[stuck[0]] + offset, 0)
            heading[stuck] = (heading[stuck[0]] + rng.choice([-1, 1]) * rng.uniform(15, 180)) % 360
        return replace(track, speed=speed, heading=heading), float(length)
