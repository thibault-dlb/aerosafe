"""Turns the trajectory of a flight into the fixed-size windows the anomaly model reads.

The sources report at different rates (1 s in the replayed history, 5 s for adsb.fi, 30 s for
OpenSky), so a window is first resampled on a regular grid that ends at its last observation.
The training scripts and the application share this module: the model sees in production exactly
what it learnt from.
"""

from dataclasses import dataclass, replace

import numpy as np

CHANNELS = ("vertical_rate", "acceleration", "turn_rate")
CONTEXT = ("altitude", "speed")


@dataclass(frozen=True)
class WindowSpec:
    """Shape of a window: `steps` intervals of `step_seconds` seconds."""

    step_seconds: int = 10
    steps: int = 30
    # Above this gap between two reports, the trajectory in between is unknown.
    max_gap_seconds: int = 60
    # Below this ground speed the reported heading is noise, as for rule R5.
    min_turn_speed: float = 50.0

    @property
    def duration_seconds(self) -> int:
        return self.step_seconds * self.steps


@dataclass(frozen=True)
class Track:
    """The reports of one flight, oldest first. A missing value is NaN."""

    times: np.ndarray  # seconds, strictly increasing
    altitude: np.ndarray  # metres
    speed: np.ndarray  # ground speed, metres per second
    heading: np.ndarray  # true heading, degrees
    # The positions are only read to tell a measurement error from a real manoeuvre.
    latitude: np.ndarray | None = None  # degrees
    longitude: np.ndarray | None = None  # degrees


@dataclass(frozen=True)
class Windows:
    """Windows of one or more flights.

    `rates` has the shape (windows, channels, steps), in the order of `CHANNELS`. `context` has
    the shape (windows, 2), in the order of `CONTEXT`. `valid` says which windows are covered by
    the reports; the values of the others mean nothing.
    """

    rates: np.ndarray
    context: np.ndarray
    valid: np.ndarray

    def __len__(self) -> int:
        return len(self.valid)

    def only_valid(self) -> "Windows":
        return self.take(self.valid)

    def take(self, selection: np.ndarray) -> "Windows":
        return Windows(self.rates[selection], self.context[selection], self.valid[selection])

    @classmethod
    def concatenate(cls, parts: list["Windows"]) -> "Windows":
        return cls(
            np.concatenate([part.rates for part in parts]),
            np.concatenate([part.context for part in parts]),
            np.concatenate([part.valid for part in parts]),
        )


@dataclass(frozen=True)
class Reach:
    """How fast a quantity can really change, plus the noise of one report."""

    rate: float  # per second
    slack: float
    # No aircraft changes faster than this one way and, at once, as fast the other way.
    reversal: float
    period: float | None = None  # set for an angle

    def allows(self, value_from: float, value_to: float, seconds: float) -> bool:
        return bool(abs(self.difference(value_from, value_to)) <= self.rate * seconds + self.slack)

    def difference(self, value_from, value_to):
        change = value_to - value_from
        if self.period is None:
            return change
        return (change + self.period / 2) % self.period - self.period / 2


class TrackCleaner:
    """Removes the values no aircraft can have reached since the previous report.

    The sources send aberrant values, such as an altitude of 914 m between two reports at
    11 575 m. The limits are well beyond the thresholds of rules R3 to R5, so real manoeuvres
    stay. When several reports in a row agree on a new level, it is accepted and a *break* is
    noted there: what happened in between is unknown.

    The longer between two reports, the more a value may have moved: 30 s apart, a level flight
    could seem to drop 1 800 m and come back. Such a report, that leaves and returns at once, is
    removed too, as is a newest report that only an impossible reversal would explain.
    """

    ALTITUDE = Reach(rate=60.0, slack=60.0, reversal=25.0)  # m/s, m, m/s
    SPEED = Reach(rate=6.0, slack=8.0, reversal=2.0)  # m/s², m/s, m/s²
    HEADING = Reach(rate=12.0, slack=8.0, reversal=6.0, period=360.0)  # °/s, °, °/s
    CONFIRMATIONS = 3

    def clean(self, track: Track) -> tuple[Track, np.ndarray]:
        """The track with NaN in place of the rejected values, and the instants of the breaks."""
        cleaned, breaks = {}, set()
        for name, reach in (
            ("altitude", self.ALTITUDE),
            ("speed", self.SPEED),
            ("heading", self.HEADING),
        ):
            values, found = self._gate(track.times, getattr(track, name), reach)
            cleaned[name] = self._without_spikes(track.times, values, reach)
            breaks.update(found)
        return replace(track, **cleaned), np.array(sorted(breaks), dtype=np.float64)

    @staticmethod
    def _without_spikes(times: np.ndarray, values: np.ndarray, reach: Reach) -> np.ndarray:
        known = np.flatnonzero(~np.isnan(values))
        if len(known) < 3:
            return values
        rates = reach.difference(values[known[:-1]], values[known[1:]]) / np.diff(times[known])
        before, after = rates[:-1], rates[1:]
        there_and_back = (before * after < 0) & (
            np.minimum(np.abs(before), np.abs(after)) > reach.reversal
        )
        rejected = known[1:-1][there_and_back]
        # Nothing after the newest report confirms it yet. After a spike, it is the way back.
        newest = (
            not there_and_back[-1]
            and abs(rates[-1]) > reach.reversal
            and abs(rates[-1] - rates[-2]) > 2 * reach.reversal
        )
        if newest:
            rejected = np.append(rejected, known[-1])
        if not len(rejected):
            return values
        cleaned = values.copy()
        cleaned[rejected] = np.nan
        return cleaned

    def _gate(
        self, times: np.ndarray, values: np.ndarray, reach: Reach
    ) -> tuple[np.ndarray, list[float]]:
        known = np.flatnonzero(~np.isnan(values))
        if len(known) < 2:
            return values, []
        moments, measured = times[known], values[known]
        jumps = np.abs(reach.difference(measured[:-1], measured[1:]))
        if np.all(jumps <= reach.rate * np.diff(moments) + reach.slack):
            return values, []

        kept = np.zeros(len(known), dtype=bool)
        kept[0] = True
        last, pending, breaks = 0, [], []
        for index in range(1, len(known)):
            seconds = moments[index] - moments[last]
            if reach.allows(measured[last], measured[index], seconds):
                kept[index] = True
                last, pending = index, []
                continue
            if pending:
                seconds = moments[index] - moments[pending[-1]]
                if not reach.allows(measured[pending[-1]], measured[index], seconds):
                    pending = []
            pending.append(index)
            if len(pending) >= self.CONFIRMATIONS:
                kept[pending] = True
                breaks.append(float(moments[pending[0]]))
                last, pending = index, []

        cleaned = values.copy()
        cleaned[known[~kept]] = np.nan
        return cleaned, breaks


class WindowBuilder:
    """Builds the windows of a track that end at the given instants."""

    def __init__(self, spec: WindowSpec | None = None, cleaner: TrackCleaner | None = None) -> None:
        self.spec = spec or WindowSpec()
        self.cleaner = cleaner or TrackCleaner()

    def build(self, track: Track, ends: np.ndarray) -> Windows:
        spec = self.spec
        track, breaks = self.cleaner.clean(track)
        ends = np.asarray(ends, dtype=np.float64)
        offsets = np.arange(spec.steps, -1, -1) * spec.step_seconds
        grid = ends[:, None] - offsets[None, :]
        # A window that spans a break has no trajectory to speak of.
        valid = np.searchsorted(breaks, grid[:, 0], side="right") == np.searchsorted(
            breaks, ends, side="right"
        )

        altitude = self._resample(track.times, track.altitude, grid, valid)
        speed = self._resample(track.times, track.speed, grid, valid)
        heading = self._resample(track.times, self._unwrap(track.heading), grid, valid)

        step = float(spec.step_seconds)
        vertical = np.diff(altitude, axis=1) / step
        acceleration = np.diff(speed, axis=1) / step
        turn = np.diff(heading, axis=1) / step
        slow = np.minimum(speed[:, 1:], speed[:, :-1]) <= spec.min_turn_speed
        turn[slow] = 0.0

        rates = np.stack([vertical, acceleration, turn], axis=1).astype(np.float32)
        context = np.stack([altitude[:, -1], speed[:, -1]], axis=1).astype(np.float32)
        return Windows(rates, context, valid)

    def _resample(
        self, times: np.ndarray, values: np.ndarray, grid: np.ndarray, valid: np.ndarray
    ) -> np.ndarray:
        """Interpolate one quantity on the grid, and clear `valid` where it is not covered."""
        known = ~np.isnan(values)
        times, values = times[known], values[known]
        if len(times) < 2:
            valid[:] = False
            return np.zeros(grid.shape)
        after = np.clip(np.searchsorted(times, grid, side="left"), 1, len(times) - 1)
        gap = times[after] - times[after - 1]
        on_a_report = np.isin(grid, times)
        inside = (grid >= times[0]) & (grid <= times[-1])
        covered = inside & (on_a_report | (gap <= self.spec.max_gap_seconds))
        valid &= covered.all(axis=1)
        return np.interp(grid, times, values)

    @staticmethod
    def _unwrap(heading: np.ndarray) -> np.ndarray:
        """Headings without the jump at north, so that 359° to 1° is a 2° change."""
        unwrapped = np.full(heading.shape, np.nan)
        known = ~np.isnan(heading)
        unwrapped[known] = np.unwrap(heading[known], period=360.0)
        return unwrapped


class Normaliser:
    """Scales windows to comparable values, with the statistics of the training windows."""

    CLIP = 12.0  # the largest scaled value, unless a model was trained with another one

    def __init__(self, mean: np.ndarray, scale: np.ndarray, clip: float | None = None) -> None:
        self.mean = np.asarray(mean, dtype=np.float32)
        self.scale = np.asarray(scale, dtype=np.float32)
        self.clip = self.CLIP if clip is None else clip

    @classmethod
    def fit(cls, windows: Windows) -> "Normaliser":
        """One mean and scale per channel and per context value, over every step."""
        flat = cls.flatten(windows)
        steps = windows.rates.shape[2]
        mean = np.zeros(flat.shape[1], dtype=np.float32)
        scale = np.ones(flat.shape[1], dtype=np.float32)
        for channel in range(len(CHANNELS)):
            columns = slice(channel * steps, (channel + 1) * steps)
            # Robust to the glitches of the data: the spread of the central 99 % of the values.
            low, high = np.percentile(flat[:, columns], [0.5, 99.5])
            central = np.clip(flat[:, columns], low, high)
            mean[columns] = central.mean()
            scale[columns] = max(float(central.std()), 1e-3)
        context = flat[:, len(CHANNELS) * steps :]
        mean[len(CHANNELS) * steps :] = context.mean(axis=0)
        scale[len(CHANNELS) * steps :] = np.maximum(context.std(axis=0), 1e-3)
        return cls(mean, scale)

    @staticmethod
    def flatten(windows: Windows) -> np.ndarray:
        """One row per window: the three channels one after the other, then the context."""
        return np.concatenate([windows.rates.reshape(len(windows), -1), windows.context], axis=1)

    def transform(self, windows: Windows) -> np.ndarray:
        scaled = (self.flatten(windows) - self.mean) / self.scale
        return np.clip(scaled, -self.clip, self.clip).astype(np.float32)


SUMMARY_NAMES = (
    tuple(
        f"{channel}_{statistic}"
        for channel in CHANNELS
        for statistic in ("last", "mean", "std", "max_abs")
    )
    + CONTEXT
)


def summarise(windows: Windows) -> np.ndarray:
    """A few statistics per window, for the models that read a table rather than a sequence."""
    columns = []
    for channel in range(len(CHANNELS)):
        values = windows.rates[:, channel, :]
        columns += [
            values[:, -1],
            values.mean(axis=1),
            values.std(axis=1),
            np.abs(values).max(axis=1),
        ]
    columns += [windows.context[:, 0], windows.context[:, 1]]
    return np.stack(columns, axis=1).astype(np.float32)
