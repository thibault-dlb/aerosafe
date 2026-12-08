"""Reads the extracted months and the archived live traffic, and samples windows from their
flights."""

import hashlib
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
LIVE = ROOT / "data" / "ai" / "live"  # the collected traffic, see `extract_flights.py --live`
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


def live_share(icao24: str) -> str:
    """The use of the flights of one aircraft: `training`, `calibration` or `test`. By aircraft,
    so that none of them both teaches and judges."""
    part = int(hashlib.sha256(icao24.encode()).hexdigest()[:8], 16) % 20
    return "training" if part < 14 else "calibration" if part < 17 else "test"


def live_flights(share: str, directory: Path = LIVE) -> Iterator[tuple[str, Track]]:
    """The airborne reports of adsb.fi of the aircraft of one share, flight by flight, as the
    application reads them: a repeated position counts as missing."""
    files = [path.as_posix() for path in sorted(directory.glob("*.parquet"))]
    if not files:
        raise SystemExit(f"no archived traffic in {directory}: run extract_flights.py --live")
    where = f"FROM read_parquet({files}) WHERE source = 'ADSBFI' AND on_ground = 0"
    connection = duckdb.connect()
    connection.execute("SET memory_limit='2GB'")
    aircraft = dict(connection.execute(f"SELECT DISTINCT flight_id, icao24 {where}").fetchall())
    wanted = [flight for flight, icao24 in aircraft.items() if live_share(icao24) == share]
    connection.execute("CREATE TABLE wanted(flight_id INTEGER)")
    connection.executemany("INSERT INTO wanted VALUES (?)", [[flight] for flight in wanted])
    columns = connection.execute(
        "SELECT flight_id, t, altitude, speed, heading, latitude, longitude, position_t "
        f"{where} AND flight_id IN (SELECT flight_id FROM wanted) ORDER BY flight_id, t"
    ).fetchnumpy()

    def values(name: str) -> np.ndarray:
        column = columns[name]
        if isinstance(column, np.ma.MaskedArray):
            return column.astype(np.float64).filled(np.nan)
        return column.astype(np.float64)

    ids = np.asarray(columns["flight_id"])
    names = ("t", "altitude", "speed", "heading", "latitude", "longitude", "position_t")
    data = {name: values(name) for name in names}
    starts = np.flatnonzero(np.diff(ids, prepend=ids[0] - 1))
    for start, stop in zip(starts, np.append(starts[1:], len(ids)), strict=True):
        part = {name: column[start:stop] for name, column in data.items()}
        # The two files of a day that changed can hold the same report twice.
        first = np.append(True, np.diff(part["t"]) > 0)
        part = {name: column[first] for name, column in part.items()}
        stale = np.append(False, part["position_t"][1:] == part["position_t"][:-1])
        yield (
            aircraft[int(ids[start])],
            Track(
                part["t"],
                part["altitude"],
                part["speed"],
                part["heading"],
                np.where(stale, np.nan, part["latitude"]),
                np.where(stale, np.nan, part["longitude"]),
            ),
        )


def contradicted(track: Track, baseline: float = 20.0) -> np.ndarray:
    """Reports whose speed or heading disagree with the way covered between two positions about
    `baseline` seconds apart, behind them when possible, else ahead. Only used to keep wrong data
    out of what the models learn from: the application judges with `evidence.py`."""
    count = len(track.times)
    wrong = np.zeros(count, dtype=bool)
    if track.latitude is None or track.longitude is None:
        return wrong
    known = np.flatnonzero(~(np.isnan(track.latitude) | np.isnan(track.longitude)))
    if len(known) < 2:
        return wrong
    times = track.times[known]
    behind = np.searchsorted(times, track.times - baseline, side="right") - 1
    backwards = (behind >= 0) & (track.times - times[np.maximum(behind, 0)] <= 60)
    ahead = np.searchsorted(times, track.times + baseline, side="left")
    nearest = np.minimum(ahead, len(times) - 1)
    forwards = (ahead < len(times)) & (times[nearest] - track.times <= 60)
    index = np.arange(count)
    first = np.where(backwards, known[np.maximum(behind, 0)], index)
    last = np.where(backwards, index, known[nearest])
    seconds = track.times[last] - track.times[first]
    placed = ~np.isnan(track.latitude[first]) & ~np.isnan(track.latitude[last])
    usable = (backwards | forwards) & (seconds > 0) & placed

    latitude, longitude = np.radians(track.latitude), np.radians(track.longitude)
    north = (latitude[last] - latitude[first]) * 6_371_000
    east = (longitude[last] - longitude[first]) * np.cos(latitude[first]) * 6_371_000
    covered = np.hypot(north, east) / np.where(seconds > 0, seconds, 1.0)

    def means(values: np.ndarray) -> np.ndarray:
        """Mean of the reports from `first` to `last`, both included; NaN without any."""
        present = ~np.isnan(values)
        totals = np.concatenate([[0.0], np.cumsum(np.where(present, values, 0.0))])
        counts = np.concatenate([[0], np.cumsum(present)])
        number = np.maximum(counts[last + 1] - counts[first], 0)
        return np.where(
            number > 0, (totals[last + 1] - totals[first]) / np.maximum(number, 1), np.nan
        )

    with np.errstate(invalid="ignore"):
        wrong = usable & (np.abs(means(track.speed) - covered) > np.maximum(15.0, 0.25 * covered))
        angle = np.radians(track.heading)
        heading = np.degrees(np.arctan2(means(np.sin(angle)), means(np.cos(angle))))
        bearing = np.degrees(np.arctan2(east, north))
        gap = np.abs((bearing - heading + 180) % 360 - 180)
        wrong |= usable & (covered > 20) & (gap > 45)
    return wrong
