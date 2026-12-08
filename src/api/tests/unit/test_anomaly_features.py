"""Cleaning of the trajectories and windows read by the anomaly model."""

import numpy as np
import pytest

from services.anomaly.features import (
    CHANNELS,
    SUMMARY_NAMES,
    Normaliser,
    Track,
    TrackCleaner,
    WindowBuilder,
    Windows,
    WindowSpec,
    summarise,
)

SPEC = WindowSpec(step_seconds=10, steps=6)


def level_flight(seconds: int = 200, every: int = 5, **changes: np.ndarray) -> Track:
    times = np.arange(0.0, seconds + 1, every)
    values = {
        "altitude": np.full(len(times), 10_000.0),
        "speed": np.full(len(times), 220.0),
        "heading": np.full(len(times), 90.0),
    }
    values.update(changes)
    return Track(times, **values)


def test_a_level_flight_has_no_rates() -> None:
    windows = WindowBuilder(SPEC).build(level_flight(), np.array([100.0, 200.0]))

    assert windows.valid.tolist() == [True, True]
    assert windows.rates.shape == (2, len(CHANNELS), SPEC.steps)
    assert np.all(windows.rates == 0)
    assert windows.context.tolist() == [[10_000.0, 220.0], [10_000.0, 220.0]]


def test_rates_do_not_depend_on_the_report_rate() -> None:
    def climbing(every: int) -> Track:
        times = np.arange(0.0, 201, every)
        return level_flight(every=every, altitude=1000.0 + 8.0 * times)

    builder = WindowBuilder(SPEC)
    fine = builder.build(climbing(1), np.array([180.0]))
    coarse = builder.build(climbing(30), np.array([180.0]))

    assert fine.valid.all() and coarse.valid.all()
    np.testing.assert_allclose(fine.rates[0, 0], 8.0, rtol=1e-5)
    np.testing.assert_allclose(coarse.rates[0, 0], 8.0, rtol=1e-5)


def test_crossing_north_is_a_small_turn() -> None:
    times = np.arange(0.0, 201, 5)
    heading = (355.0 + 0.5 * times) % 360

    windows = WindowBuilder(SPEC).build(level_flight(heading=heading), np.array([60.0]))

    np.testing.assert_allclose(windows.rates[0, 2], 0.5, rtol=1e-4)


def test_the_heading_of_a_slow_aircraft_is_ignored() -> None:
    times = np.arange(0.0, 201, 5)
    track = level_flight(speed=np.full(len(times), 20.0), heading=(7.0 * times) % 360)

    windows = WindowBuilder(SPEC).build(track, np.array([100.0]))

    assert np.all(windows.rates[0, 2] == 0)


@pytest.mark.parametrize("end", [30.0, 400.0])
def test_a_window_the_reports_do_not_cover_is_not_valid(end: float) -> None:
    windows = WindowBuilder(SPEC).build(level_flight(), np.array([end]))

    assert windows.valid.tolist() == [False]


def test_a_long_silence_makes_the_window_invalid() -> None:
    times = np.concatenate([np.arange(0.0, 101, 5), np.arange(200.0, 301, 5)])
    track = Track(
        times,
        np.full(len(times), 10_000.0),
        np.full(len(times), 220.0),
        np.full(len(times), 90.0),
    )

    windows = WindowBuilder(SPEC).build(track, np.array([100.0, 220.0]))

    assert windows.valid.tolist() == [True, False]


def test_a_quantity_never_reported_makes_the_window_invalid() -> None:
    track = level_flight(speed=np.full(41, np.nan))

    windows = WindowBuilder(SPEC).build(track, np.array([100.0]))

    assert windows.valid.tolist() == [False]


def test_an_aberrant_value_is_removed() -> None:
    altitude = np.full(41, 11_575.0)
    altitude[20] = 914.0

    cleaned, breaks = TrackCleaner().clean(level_flight(altitude=altitude))

    assert np.isnan(cleaned.altitude[20])
    assert np.nansum(cleaned.altitude == 11_575.0) == 40
    assert len(breaks) == 0


def test_a_real_fast_descent_is_kept() -> None:
    times = np.arange(0.0, 201, 5)
    altitude = 12_000.0 - 45.0 * times

    cleaned, breaks = TrackCleaner().clean(level_flight(altitude=altitude))

    np.testing.assert_array_equal(cleaned.altitude, altitude)
    assert len(breaks) == 0


def test_a_new_level_confirmed_by_the_reports_is_accepted_as_a_break() -> None:
    altitude = np.full(41, 3_000.0)
    altitude[20:] = 9_000.0

    cleaned, breaks = TrackCleaner().clean(level_flight(altitude=altitude))

    assert breaks.tolist() == [100.0]
    assert not np.isnan(cleaned.altitude[20:]).any()
    windows = WindowBuilder(SPEC).build(level_flight(altitude=altitude), np.array([90.0, 130.0]))
    assert windows.valid.tolist() == [True, False]


def test_a_jump_not_yet_confirmed_leaves_the_window_uncovered() -> None:
    altitude = np.full(41, 3_000.0)
    altitude[-1] = 9_000.0

    windows = WindowBuilder(SPEC).build(level_flight(altitude=altitude), np.array([200.0]))

    assert windows.valid.tolist() == [False]


def test_scattered_nonsense_is_never_confirmed() -> None:
    altitude = np.full(41, 3_000.0)
    altitude[10:13] = [9_000.0, 100.0, 14_000.0]

    cleaned, breaks = TrackCleaner().clean(level_flight(altitude=altitude))

    assert np.isnan(cleaned.altitude[10:13]).all()
    assert len(breaks) == 0


def reports_every_30_s(altitude: list[float], heading: list[float] | None = None) -> Track:
    count = len(altitude)
    return Track(
        np.arange(count) * 30.0,
        np.array(altitude, dtype=float),
        np.full(count, 220.0),
        np.array(heading if heading is not None else [90.0] * count, dtype=float),
    )


def test_a_report_that_leaves_and_comes_straight_back_is_removed() -> None:
    # 1 800 m in 30 s could be reached, not left again at once.
    track = reports_every_30_s([11_887.0, 11_887.0, 10_040.0, 11_887.0, 11_887.0])

    cleaned, breaks = TrackCleaner().clean(track)

    assert np.isnan(cleaned.altitude).tolist() == [False, False, True, False, False]
    assert len(breaks) == 0


def test_a_manoeuvre_that_swings_within_what_an_aircraft_can_do_is_kept() -> None:
    times = np.arange(0.0, 241, 5)
    altitude = 8_000.0 + 200.0 * np.sin(2 * np.pi * times / 60)
    heading = (0.0 + 25.0 * np.sin(2 * np.pi * times / 60)) % 360  # swings across north
    track = Track(times, altitude, np.full(len(times), 220.0), heading)

    cleaned, _ = TrackCleaner().clean(track)

    np.testing.assert_array_equal(cleaned.altitude, altitude)
    np.testing.assert_array_equal(cleaned.heading, heading)


def test_a_newest_report_that_only_a_reversal_would_explain_waits_for_the_next() -> None:
    climbing = [9_000.0, 9_300.0, 9_600.0]  # 10 m/s

    spiked, _ = TrackCleaner().clean(reports_every_30_s([*climbing, 8_000.0]))
    diving, _ = TrackCleaner().clean(reports_every_30_s([*climbing, 9_600.0, 8_600.0]))

    assert np.isnan(spiked.altitude).tolist() == [False, False, False, True]
    assert not np.isnan(diving.altitude).any()


def windows_of(rates: np.ndarray) -> Windows:
    count = len(rates)
    context = np.column_stack([np.linspace(1000, 2000, count), np.linspace(200, 240, count)])
    return Windows(rates.astype(np.float32), context.astype(np.float32), np.ones(count, dtype=bool))


def test_the_normaliser_scales_each_channel() -> None:
    rng = np.random.default_rng(0)
    rates = rng.normal(0, [[10.0], [0.5], [1.0]], size=(500, 3, 6))
    windows = windows_of(rates)

    normaliser = Normaliser.fit(windows)
    scaled = normaliser.transform(windows)

    assert scaled.shape == (500, 3 * 6 + 2)
    for channel in range(3):
        assert scaled[:, channel * 6 : (channel + 1) * 6].std() == pytest.approx(1.0, abs=0.1)


def test_the_normaliser_clips_extreme_values() -> None:
    windows = windows_of(np.zeros((10, 3, 6)))
    normaliser = Normaliser(np.zeros(20), np.full(20, 0.001))

    assert normaliser.transform(windows).max() == Normaliser.CLIP


def test_the_summary_has_one_column_per_name() -> None:
    rates = np.zeros((2, 3, 6))
    rates[1, 0] = [0, 0, 0, 0, 0, -12]

    table = summarise(windows_of(rates))

    assert table.shape == (2, len(SUMMARY_NAMES))
    assert table[1, SUMMARY_NAMES.index("vertical_rate_last")] == -12
    assert table[1, SUMMARY_NAMES.index("vertical_rate_max_abs")] == 12


def test_windows_can_be_filtered_and_joined() -> None:
    first = windows_of(np.zeros((3, 3, 6)))
    second = Windows(first.rates, first.context, np.array([True, False, True]))

    joined = Windows.concatenate([first, second.only_valid()])

    assert len(joined) == 5
    assert joined.valid.all()
