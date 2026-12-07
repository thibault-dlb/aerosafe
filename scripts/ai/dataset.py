"""Reads the extracted months and samples windows from their flights."""

import sys
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "api"))

from services.anomaly.features import Track, WindowBuilder, Windows  # noqa: E402

POINTS = ROOT / "data" / "ai" / "tracks"  # one point every 5 s
FINE = ROOT / "data" / "ai" / "fine"  # a sample of the flights, every second
CACHE = ROOT / "data" / "ai" / "cache"
# Flights with this remainder are never used to train: they calibrate the scores.
CALIBRATION_REMAINDER = 0
CALIBRATION_MODULO = 20


def thinned(track: Track, step: int) -> Track:
    """The reports a source with a period of `step` seconds would have sent."""
    keep = np.flatnonzero((track.times.astype(np.int64) % step) == 0)
    names = ("times", "altitude", "speed", "heading", "latitude", "longitude")
    return Track(*(getattr(track, name)[keep] for name in names))


def flights_of(
    month: int, year: int = 2022, directory: Path = POINTS
) -> Iterator[tuple[int, Track]]:
    path = (directory / f"{year}-{month:02d}.parquet").as_posix()
    columns = duckdb.connect().execute(f"SELECT * FROM read_parquet('{path}')").fetchnumpy()

    def values(name: str) -> np.ndarray:
        column = columns[name]
        if isinstance(column, np.ma.MaskedArray):
            return column.astype(np.float64).filled(np.nan)
        return column.astype(np.float64)

    ids = np.asarray(columns["flight_id"])
    times, altitude = values("t"), values("altitude")
    speed, heading = values("speed"), values("heading")
    latitude, longitude = values("latitude"), values("longitude")
    starts = np.flatnonzero(np.diff(ids, prepend=ids[0] - 1))
    for start, stop in zip(starts, np.append(starts[1:], len(ids)), strict=True):
        part = slice(start, stop)
        yield (
            int(ids[start]),
            Track(
                times[part],
                altitude[part],
                speed[part],
                heading[part],
                latitude[part],
                longitude[part],
            ),
        )


def is_calibration(flight_id: int) -> bool:
    return flight_id % CALIBRATION_MODULO == CALIBRATION_REMAINDER


def plausible(windows: Windows) -> np.ndarray:
    """Windows without a value no aircraft can produce, which can only be a glitch of the data.

    The limits are far beyond the thresholds of the rules, so that real manoeuvres stay.
    """
    rates = np.abs(windows.rates)
    altitude, speed = windows.context[:, 0], windows.context[:, 1]
    return (
        (rates[:, 0].max(axis=1) < 60)
        & (rates[:, 1].max(axis=1) < 8)
        & (rates[:, 2].max(axis=1) < 12)
        & (altitude > -200)
        & (altitude < 16_000)
        & (speed > 30)
        & (speed < 360)
    )


def _sample_month(
    month: int, builder: WindowBuilder, per_flight: int, calibration: bool
) -> Windows:
    rng = np.random.default_rng(month)
    parts = []
    duration = builder.spec.duration_seconds
    for flight_id, track in flights_of(month):
        if is_calibration(flight_id) != calibration:
            continue
        ends = track.times[track.times >= track.times[0] + duration]
        if not len(ends):
            continue
        if len(ends) > per_flight:
            ends = rng.choice(ends, per_flight, replace=False)
        windows = builder.build(track, ends)
        selection = windows.valid & plausible(windows)
        if selection.any():
            parts.append(windows.take(selection))
    return Windows.concatenate(parts)


def sample_windows(
    builder: WindowBuilder,
    months: list[int],
    per_flight: int,
    calibration: bool = False,
    workers: int = 2,  # each one holds a month of points in memory
) -> Windows:
    """At most `per_flight` windows of each flight, at random instants.

    The calibration flights are either the only ones read or left out. The result is kept in
    `data/ai/cache`, so that a second run with the same arguments reads it back.
    """
    spec = builder.spec
    kind = "calibration" if calibration else "training"
    name = "-".join(str(month) for month in months)
    path = CACHE / f"{kind}-{spec.step_seconds}x{spec.steps}-{per_flight}-{name}.npz"
    if path.exists():
        with np.load(path) as stored:
            return Windows(stored["rates"], stored["context"], stored["valid"])
    with ProcessPoolExecutor(max_workers=min(workers, len(months))) as pool:
        parts = list(
            pool.map(
                _sample_month, months, repeat(builder), repeat(per_flight), repeat(calibration)
            )
        )
    windows = Windows.concatenate(parts)
    CACHE.mkdir(parents=True, exist_ok=True)
    np.savez(path, rates=windows.rates, context=windows.context, valid=windows.valid)
    return windows
