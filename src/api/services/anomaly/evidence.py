"""The clues that tell a measurement error from a real manoeuvre.

A rule or the model points at an instant of a flight. What the aircraft did there is judged on:
- the shape of the largest jump of each quantity: does it come back, or does it last and go on;
- the values no aircraft can reach (`TrackCleaner`);
- whether the reported speed and heading agree with the distance actually covered on the map;
- values that stay exactly the same, and how long the flight has been followed: a source often
  starts with a wrong speed, holds it, and corrects it little by little.
"""

from dataclasses import dataclass

import numpy as np

from services.anomaly.features import Reach, Track, TrackCleaner

# Seconds looked at before and after the instant. Less is available after it while it happens.
BEFORE_SECONDS = 120.0
AFTER_SECONDS = 60.0
# Seconds over which a jump is followed, to see whether it comes back.
FOLLOW_SECONDS = 45.0
# Seconds between the two positions of the second comparison with the map: the noise of a
# computed position, large over 5 s, fades.
BASELINE_SECONDS = 20.0
# Beyond this, a flight has been followed long enough for it not to matter.
SETTLED_SECONDS = 300.0
EARTH_RADIUS_M = 6_371_000.0

# The thresholds of rules R3 to R5 give the scale of each quantity.
QUANTITIES = (
    ("altitude", 30.0, TrackCleaner.ALTITUDE),
    ("speed", 2.0, TrackCleaner.SPEED),
    ("heading", 5.0, TrackCleaner.HEADING),
)
PER_QUANTITY = (
    "largest_rate",
    "reversal",
    "persistence",
    "follow_through",
    "sharpness",
    "large_steps",
    "rejected",
    "breaks",
)
POSITION_CLUES = (
    "speed_gap",
    "speed_gap_at_jump",
    "heading_gap",
    "heading_gap_at_jump",
    "position_jump",
    "positions_known",
)
CONTEXT_CLUES = ("report_interval", "seconds_after", "altitude", "speed")
LONG_CLUES = (
    "long_speed_gap",
    "long_speed_gap_at_jump",
    "long_heading_gap",
    "long_heading_gap_at_jump",
    "followed",
    "frozen",
)

EVIDENCE_NAMES = (
    tuple(f"{name}_{clue}" for name, _, _ in QUANTITIES for clue in PER_QUANTITY)
    + POSITION_CLUES
    + CONTEXT_CLUES
    + LONG_CLUES
)


@dataclass(frozen=True)
class Evidence:
    values: np.ndarray  # in the order of EVIDENCE_NAMES
    seconds_after: float  # of reports after the instant
    reports: int


class EvidenceExtractor:
    def __init__(self, cleaner: TrackCleaner | None = None) -> None:
        self.cleaner = cleaner or TrackCleaner()

    def sharpest_instant(self, track: Track, start: float, end: float) -> float:
        """The report of `start` to `end` that departs the most from the one before it, once the
        impossible values are removed, as they are before a window is scored. `end` when there
        is no such report."""
        cleaned, _ = self.cleaner.clean(track)
        sharpest, instant = 0.0, end
        for name, scale, reach in QUANTITIES:
            values = getattr(cleaned, name)
            known = ~np.isnan(values)
            times, values = cleaned.times[known], values[known]
            steps = np.abs(reach.difference(values[:-1], values[1:]))
            rates = steps / np.maximum(np.diff(times), 1.0) / scale
            rates[(times[1:] < start) | (times[1:] > end)] = 0.0
            if len(rates) and rates.max() > sharpest:
                index = int(np.argmax(rates))
                sharpest, instant = float(rates[index]), float(times[index + 1])
        return instant

    def extract(self, track: Track, at: float) -> Evidence | None:
        """The clues around `at`, or `None` when there are too few reports to say anything."""
        around = (track.times >= at - BEFORE_SECONDS) & (track.times <= at + AFTER_SECONDS)
        indices = np.flatnonzero(around)
        if len(indices) < 3:
            return None
        part = self._slice(track, indices)
        cleaned, breaks = self.cleaner.clean(part)

        values: list[float] = []
        jump_time = at
        largest = 0.0
        for name, scale, reach in QUANTITIES:
            clues, when, size = self._shape(part.times, getattr(part, name), at, scale, reach)
            rejected = np.isnan(getattr(cleaned, name)) & ~np.isnan(getattr(part, name))
            values += [*clues, min(float(rejected.sum()), 10.0), min(float(len(breaks)), 5.0)]
            if size > largest:
                largest, jump_time = size, when

        values += self._positions(part, jump_time)
        after = float(max(part.times[-1] - at, 0.0))
        values += [
            float(min(np.median(np.diff(part.times)), 60.0)) / 10.0,
            min(after, AFTER_SECONDS) / AFTER_SECONDS,
            self._median(part.altitude) / 10_000.0,
            self._median(part.speed) / 200.0,
        ]
        values += self._positions_apart(part, jump_time)
        values += [
            float(np.clip(at - track.times[0], 0.0, SETTLED_SECONDS)) / SETTLED_SECONDS,
            self._frozen(part),
        ]
        array = np.nan_to_num(np.array(values, dtype=np.float32), posinf=50.0, neginf=-50.0)
        return Evidence(np.clip(array, -50.0, 50.0), after, len(indices))

    @staticmethod
    def _slice(track: Track, indices: np.ndarray) -> Track:
        latitude = None if track.latitude is None else track.latitude[indices]
        longitude = None if track.longitude is None else track.longitude[indices]
        return Track(
            track.times[indices],
            track.altitude[indices],
            track.speed[indices],
            track.heading[indices],
            latitude,
            longitude,
        )

    @staticmethod
    def _median(values: np.ndarray) -> float:
        known = values[~np.isnan(values)]
        return float(np.median(known)) if len(known) else 0.0

    def _shape(
        self, times: np.ndarray, values: np.ndarray, at: float, scale: float, reach: Reach
    ) -> tuple[list[float], float, float]:
        """Shape of the largest jump of one quantity near `at`: clues, its time and its size."""
        known = ~np.isnan(values)
        times, values = times[known], values[known]
        if len(times) < 3:
            return [0.0] * 6, at, 0.0
        steps = reach.difference(values[:-1], values[1:])
        rates = steps / np.maximum(np.diff(times), 1.0)
        near = np.flatnonzero((times[1:] >= at - 30.0) & (times[1:] <= at + 10.0))
        candidates = near if len(near) else np.arange(len(rates))
        jump = int(candidates[np.argmax(np.abs(rates[candidates]))])
        size = float(abs(steps[jump]))
        if size <= reach.slack / 4:
            return [float(abs(rates[jump])) / scale, 0.0, 1.0, 0.0, 0.0, 0.0], at, 0.0

        direction = np.sign(steps[jump])
        base = values[jump]
        followed = (times > times[jump]) & (times <= times[jump + 1] + FOLLOW_SECONDS)
        later = reach.difference(base, values[followed]) * direction
        # Does it come back: 1 when a later report returns where the jump started from.
        reversal = float(np.clip(1.0 - later[1:].min() / size, 0.0, 1.5)) if len(later) > 1 else 0.0
        # Does it last: share of the later reports that stay beyond half of the jump.
        persistence = float(np.mean(later[1:] > size / 2)) if len(later) > 1 else 0.5
        # Does it go on in the same direction, as a manoeuvre does, rather than stay flat.
        follow = float(np.clip((later[-1] - later[0]) / size, -3.0, 5.0)) if len(later) > 1 else 0.0
        # A manoeuvre starts progressively; a defect jumps from one report to the next.
        previous = rates[jump - 1] if jump > 0 else 0.0
        sharpness = float(abs(rates[jump] - previous)) / scale
        large = float(np.sum(np.abs(steps) > size / 2))
        clues = [
            float(abs(rates[jump])) / scale,
            reversal,
            persistence,
            follow,
            sharpness,
            min(large, 20.0) / 4.0,
        ]
        return clues, float(times[jump + 1]), size / max(reach.slack, 1.0)

    @staticmethod
    def _frozen(track: Track) -> float:
        """Share of the reports that repeat both the speed and the heading of the one before."""
        same = (np.diff(track.speed) == 0) & (np.diff(track.heading) == 0)
        return float(same.mean()) if len(same) else 0.0

    def _positions_apart(self, track: Track, jump_time: float) -> list[float]:
        """The gaps between the reports and the map, over positions `BASELINE_SECONDS` apart."""
        unknown = [0.0] * 4
        if track.latitude is None or track.longitude is None:
            return unknown
        known = np.flatnonzero(~(np.isnan(track.latitude) | np.isnan(track.longitude)))
        if len(known) < 2:
            return unknown
        times = track.times[known]
        ahead = np.searchsorted(times, times + BASELINE_SECONDS, side="left")
        paired = ahead < len(times)
        if not paired.any():
            return unknown
        first, last = known[paired], known[ahead[paired]]
        latitude = np.radians(track.latitude)
        longitude = np.radians(track.longitude)
        north = (latitude[last] - latitude[first]) * EARTH_RADIUS_M
        east = (longitude[last] - longitude[first]) * np.cos(latitude[first]) * EARTH_RADIUS_M
        covered = np.hypot(north, east) / (track.times[last] - track.times[first])

        def means(values: np.ndarray) -> np.ndarray:
            """Mean of the reports of each pair, both ends included."""
            present = ~np.isnan(values)
            totals = np.concatenate([[0.0], np.cumsum(np.where(present, values, 0.0))])
            counts = np.concatenate([[0], np.cumsum(present)])
            number = counts[last + 1] - counts[first]
            with np.errstate(invalid="ignore"):
                return np.where(number > 0, (totals[last + 1] - totals[first]) / number, np.nan)

        speed_gap = np.abs(means(track.speed) - covered) / np.maximum(covered, 50.0)
        angle = np.radians(track.heading)
        heading = np.degrees(np.arctan2(means(np.sin(angle)), means(np.cos(angle))))
        bearing = np.degrees(np.arctan2(east, north))
        heading_gap = np.abs((bearing - heading + 180) % 360 - 180) / 30.0
        heading_gap = np.where(covered > 30.0, heading_gap, np.nan)
        at_jump = (track.times[first] <= jump_time + 15) & (track.times[last] >= jump_time - 15)

        results = []
        for gap, scale in ((speed_gap, 5.0), (heading_gap, 1.0)):
            for chosen, reduce in ((gap, np.median), (gap[at_jump], np.max)):
                chosen = chosen[~np.isnan(chosen)]
                results.append(float(reduce(chosen)) * scale if len(chosen) else 0.0)
        return results

    def _positions(self, track: Track, jump_time: float) -> list[float]:
        """How far the reported speed and heading are from the movement on the map."""
        unknown = [0.0] * 5 + [0.0]
        if track.latitude is None or track.longitude is None:
            return unknown
        known = ~(np.isnan(track.latitude) | np.isnan(track.longitude))
        if known.sum() < 3:
            return unknown
        times = track.times[known]
        latitude = np.radians(track.latitude[known])
        longitude = np.radians(track.longitude[known])
        north = np.diff(latitude) * EARTH_RADIUS_M
        east = np.diff(longitude) * np.cos(latitude[:-1]) * EARTH_RADIUS_M
        seconds = np.maximum(np.diff(times), 1.0)
        covered = np.hypot(north, east) / seconds
        bearing = np.degrees(np.arctan2(east, north)) % 360

        speed = track.speed[known]
        heading = track.heading[known]
        mean_speed = (speed[:-1] + speed[1:]) / 2
        speed_gap = np.abs(covered - mean_speed) / np.maximum(mean_speed, 50.0)
        turn = (heading[1:] - heading[:-1] + 180) % 360 - 180
        mean_heading = (heading[:-1] + turn / 2) % 360
        heading_gap = np.abs((bearing - mean_heading + 180) % 360 - 180)
        heading_gap = np.where(covered > 30.0, heading_gap, np.nan) / 30.0

        at_jump = np.abs(times[1:] - jump_time) <= 15.0

        def median(values: np.ndarray, selection: np.ndarray | None = None) -> float:
            chosen = values if selection is None else values[selection]
            chosen = chosen[~np.isnan(chosen)]
            return float(np.median(chosen)) if len(chosen) else 0.0

        def worst(values: np.ndarray) -> float:
            chosen = values[at_jump]
            chosen = chosen[~np.isnan(chosen)]
            return float(chosen.max()) if len(chosen) else 0.0

        return [
            median(speed_gap) * 5,
            worst(speed_gap) * 5,
            median(heading_gap),
            worst(heading_gap),
            float(covered.max()) / 300.0,
            1.0,
        ]
