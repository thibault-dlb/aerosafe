"""Scoring of the traffic, review of the alerts, comparison and their place in the engine."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest

from core.data_mode import DataMode
from models import Alert, Rule
from services.anomaly.features import Track
from services.anomaly.judge import AlertReviewer
from services.anomaly.model import Factor
from services.anomaly.scorer import AnomalyScorer, ScoringThrottle
from services.anomaly.service import AlertFact, AnomalyService
from services.anomaly.tracks import TrackReader
from services.rules.base import AircraftSnapshot, StateSample
from services.rules.engine import RulesEngine
from services.rules.registry import RuleRegistry
from tests import anomaly_support as support

NOW = datetime(2026, 11, 9, 12, tzinfo=UTC)
SECOND = timedelta(seconds=1)


def track(turn_rate: float = 0.0, seconds: int = 360, end: datetime = NOW) -> Track:
    times = np.arange(end.timestamp() - seconds, end.timestamp() + 1, 5)
    heading = (90 + turn_rate * np.clip(times - (times[-1] - 60), 0, None)) % 360
    return Track(times, np.full(len(times), 10_000.0), np.full(len(times), 200.0), heading)


def snapshot(
    aircraft_id: int, at: datetime = NOW, on_ground: bool = False, flight_id: int | None = None
) -> AircraftSnapshot:
    sample = StateSample(
        at, at, 10_000.0, 200.0, 90.0, on_ground, aircraft_id if flight_id is None else flight_id
    )
    return AircraftSnapshot(aircraft_id=aircraft_id, icao24=f"{aircraft_id:06x}", latest=sample)


def result(rows: list) -> MagicMock:
    value = MagicMock()
    value.all.return_value = rows
    value.first.return_value = rows[0] if rows else None
    value.one.return_value = rows[0] if rows else None
    value.scalar_one.return_value = rows[0] if rows else None
    return value


FACTOR_ROWS = [(factor, index) for index, factor in enumerate(Factor, start=1)]


def scorer(tmp_path: Path, tracks: dict[int, Track], throttle: ScoringThrottle | None = None):
    session = MagicMock()
    # The model row is inserted, read back, then the factors, then the scores are inserted.
    session.execute = AsyncMock(
        side_effect=[result([]), result([7]), result(FACTOR_ROWS), result([])]
    )
    reader = MagicMock()
    reader.of_flights = AsyncMock(return_value=tracks)
    model = support.anomaly_model(tmp_path)
    return AnomalyScorer(session, model, throttle or ScoringThrottle(), reader), session, reader


async def test_each_aircraft_in_flight_gets_its_assessment(tmp_path: Path) -> None:
    scoring, session, reader = scorer(tmp_path, {1: track(), 2: track(turn_rate=6.0)})
    on_ground = snapshot(3, on_ground=True)

    annotated = await scoring.annotate([snapshot(1), snapshot(2), on_ground], DataMode.OPENSKY)

    calm, turning, ground = annotated
    assert calm.anomaly is not None and calm.anomaly.score == pytest.approx(0.0, abs=1e-3)
    assert turning.anomaly is not None and turning.anomaly.factor is Factor.HEADING
    assert ground.anomaly is None
    [flights, start, end], kwargs = reader.of_flights.await_args
    assert (flights, end, kwargs) == ([1, 2], NOW, {"every": None})
    assert start == NOW - timedelta(seconds=360)
    rows = session.execute.await_args_list[-1].args[1]
    assert [row["aircraft_id"] for row in rows] == [1, 2]
    assert rows[1]["model_id"] == 7 and rows[1]["factor_id"] == 3
    assert rows[1]["scored_at"] == NOW


async def test_the_history_is_read_every_5_seconds(tmp_path: Path) -> None:
    scoring, _, reader = scorer(tmp_path, {1: track()})

    await scoring.annotate([snapshot(1)], DataMode.REPLAY)

    assert reader.of_flights.await_args.kwargs == {"every": 5}


@pytest.mark.parametrize(
    "tracks",
    [
        {},  # no report
        {1: track(seconds=60)},  # too short for a window
        {1: track(end=NOW + timedelta(hours=1), seconds=60)},  # only later reports
    ],
)
async def test_an_aircraft_without_a_window_is_not_scored(tmp_path: Path, tracks: dict) -> None:
    scoring, session, _ = scorer(tmp_path, tracks)

    [annotated] = await scoring.annotate([snapshot(1)], DataMode.OPENSKY)

    assert annotated.anomaly is None
    session.execute.assert_not_awaited()


async def test_a_slow_aircraft_is_left_alone_until_the_next_period(tmp_path: Path) -> None:
    slow = track()
    slow.speed[:] = 55.0
    throttle = ScoringThrottle()
    scoring, session, _ = scorer(tmp_path, {1: slow}, throttle)

    [annotated] = await scoring.annotate([snapshot(1)], DataMode.ADSBFI)

    assert annotated.anomaly is None
    session.execute.assert_not_awaited()
    assert not throttle.due(DataMode.ADSBFI, 1, NOW + 5 * SECOND)


async def test_a_slow_aircraft_is_scored_by_the_model_of_the_slow_ones(tmp_path: Path) -> None:
    slow = track(turn_rate=6.0)
    slow.speed[:] = 55.0
    session = MagicMock()
    # A row for each of the two models, then the factors, then the scores.
    session.execute = AsyncMock(
        side_effect=[
            result([]),
            result([7]),
            result([]),
            result([9]),
            result(FACTOR_ROWS),
            result([]),
        ]
    )
    reader = MagicMock()
    reader.of_flights = AsyncMock(return_value={1: track(), 2: slow})
    scoring = AnomalyScorer(
        session,
        support.anomaly_model(tmp_path),
        ScoringThrottle(),
        reader,
        slow=support.slow_model(tmp_path),
    )

    calm, turning = await scoring.annotate([snapshot(1), snapshot(2)], DataMode.ADSBFI)

    assert calm.anomaly is not None and turning.anomaly is not None
    assert turning.anomaly.factor is Factor.HEADING
    rows = session.execute.await_args_list[-1].args[1]
    assert [(row["aircraft_id"], row["model_id"]) for row in rows] == [(1, 7), (2, 9)]


async def test_nothing_is_read_when_no_aircraft_is_due(tmp_path: Path) -> None:
    throttle = ScoringThrottle(period_seconds=30)
    throttle.mark(DataMode.OPENSKY, 1, NOW - 10 * SECOND)
    scoring, _, reader = scorer(tmp_path, {1: track()}, throttle)

    await scoring.annotate([snapshot(1), snapshot(2, flight_id=0)], DataMode.ADSBFI)
    assert reader.of_flights.await_count == 1  # another source has its own memory
    reader.of_flights.reset_mock()
    await scoring.annotate([snapshot(1)], DataMode.OPENSKY)
    reader.of_flights.assert_not_awaited()


def test_the_throttle_lets_a_period_pass_or_a_restart() -> None:
    throttle = ScoringThrottle(period_seconds=30)
    throttle.mark(DataMode.REPLAY, 1, NOW)

    assert not throttle.due(DataMode.REPLAY, 1, NOW + 29 * SECOND)
    assert throttle.due(DataMode.REPLAY, 1, NOW + 30 * SECOND)
    assert throttle.due(DataMode.REPLAY, 1, NOW - SECOND)
    assert throttle.due(DataMode.REPLAY, 2, NOW)


def test_the_throttle_forgets_the_old_aircraft() -> None:
    throttle = ScoringThrottle()
    for aircraft in range(20_000):
        throttle.mark(DataMode.ADSBFI, aircraft, NOW - timedelta(hours=2))

    throttle.mark(DataMode.ADSBFI, 20_000, NOW)

    assert len(throttle._last) == 1


def report(at: float, positioned_at: float | None, latitude: float | None) -> SimpleNamespace:
    return SimpleNamespace(
        at=at,
        altitude=1000.0,
        speed=None,
        heading=90.0,
        latitude=latitude,
        longitude=latitude,
        positioned_at=positioned_at,
    )


def test_a_position_repeated_from_the_previous_report_counts_as_missing() -> None:
    built = TrackReader.track([report(0, 0, 48.0), report(5, 0, 48.0), report(10, 10, 48.1)])

    assert np.isnan(built.latitude).tolist() == [False, True, False]
    assert np.isnan(built.speed).all()
    assert built.times.tolist() == [0.0, 5.0, 10.0]


def alert(alert_id: int, aircraft_id: int, rule: str = "R3") -> Alert:
    return Alert(
        id=alert_id,
        aircraft_id=aircraft_id,
        rule_id=1,
        rule=Rule(code=rule),
        triggered_at=NOW,
        message=rule,
    )


async def test_the_pending_alerts_get_a_verdict(tmp_path: Path) -> None:
    spiked = track()
    spiked.altitude[-3] = 500.0
    spiked_alert, calm_alert, unheard = alert(1, 1), alert(2, 2), alert(3, 3)
    session = MagicMock()
    session.scalars = AsyncMock(return_value=result([spiked_alert, calm_alert, unheard]))
    session.execute = AsyncMock(return_value=result([("ERROR", 1), ("REAL", 2), ("UNSURE", 3)]))
    session.flush = AsyncMock()
    reader = MagicMock()
    reader.of_aircraft = AsyncMock(return_value={1: spiked, 2: track()})
    reviewer = AlertReviewer(session, support.verdict_model(tmp_path), reader)

    judged = await reviewer.review(NOW, DataMode.OPENSKY)

    assert judged == 2
    assert (spiked_alert.verdict_id, calm_alert.verdict_id, unheard.verdict_id) == (1, 2, None)
    assert spiked_alert.error_probability > 0.9
    assert spiked_alert.judged_at == NOW


@pytest.mark.parametrize(("rule", "verdict"), [("IA", 1), ("R4", 2)])
async def test_a_score_is_judged_where_its_minutes_depart_the_most(
    tmp_path: Path, rule: str, verdict: int
) -> None:
    long_ago = track(seconds=420)
    first = int(np.searchsorted(long_ago.times, NOW.timestamp() - 250))
    long_ago.speed[first:] += 30.0  # the sharpest change of the five minutes scored
    long_ago.altitude[first + 2] = 500.0  # an impossible value next to it
    pending = alert(1, 1, rule)
    session = MagicMock()
    session.scalars = AsyncMock(return_value=result([pending]))
    session.execute = AsyncMock(return_value=result([("ERROR", 1), ("REAL", 2), ("UNSURE", 3)]))
    session.flush = AsyncMock()
    reader = MagicMock()
    reader.of_aircraft = AsyncMock(return_value={1: long_ago})

    await AlertReviewer(session, support.verdict_model(tmp_path), reader).review(
        NOW, DataMode.OPENSKY
    )

    assert pending.verdict_id == verdict


async def test_a_replay_judges_only_what_has_happened(tmp_path: Path) -> None:
    later = track(end=NOW + timedelta(seconds=60), seconds=420)
    later.altitude[-2] = 500.0  # after the simulated instant
    pending = alert(1, 1)
    session = MagicMock()
    session.scalars = AsyncMock(return_value=result([pending]))
    session.execute = AsyncMock(return_value=result([("ERROR", 1), ("REAL", 2), ("UNSURE", 3)]))
    session.flush = AsyncMock()
    reader = MagicMock()
    reader.of_aircraft = AsyncMock(return_value={1: later})

    await AlertReviewer(session, support.verdict_model(tmp_path), reader).review(
        NOW, DataMode.REPLAY
    )

    assert pending.verdict_id == 2


async def test_without_a_pending_alert_nothing_is_read(tmp_path: Path) -> None:
    session = MagicMock()
    session.scalars = AsyncMock(return_value=result([]))
    reader = MagicMock()

    reviewer = AlertReviewer(session, support.verdict_model(tmp_path), reader)

    assert await reviewer.review(NOW, DataMode.OPENSKY) == 0
    reader.of_aircraft.assert_not_called()


def fact(aircraft: int, code: str, seconds: int = 0, verdict: str | None = None) -> AlertFact:
    return AlertFact(aircraft, code, NOW + seconds * SECOND, verdict)


def test_the_alerts_are_counted_per_rule_and_verdict() -> None:
    counts = AnomalyService.counts(
        [fact(1, "IA", verdict="REAL"), fact(1, "R3", verdict="ERROR"), fact(2, "R3")]
        + [fact(3, "R1")]
    )

    assert [count.rule_code for count in counts] == ["R1", "R3", "IA"]
    assert (counts[1].alerts, counts[1].probable_errors) == (2, 1)
    assert counts[2].real == 1


def test_alerts_of_the_same_aircraft_close_in_time_are_the_same_situation() -> None:
    facts = [
        fact(1, "IA"),
        fact(1, "R3", 90),  # seen by both
        fact(2, "IA"),  # the model alone
        fact(3, "R4", verdict="ERROR"),  # the rules alone, from bad data
        fact(4, "R5"),
        fact(4, "IA", 600),  # too late to be the same
        fact(5, "R1"),  # a delay rule is not compared
        fact(6, "IA", -7200),  # outside the period
    ]

    overlap = AnomalyService.overlap(facts, NOW - timedelta(hours=1), NOW + timedelta(hours=1))

    assert (overlap.both, overlap.ai_only) == (1, 2)
    assert (overlap.rules_only, overlap.rules_only_errors) == (2, 1)
    assert overlap.tolerance_seconds == 120


async def test_the_comparison_gathers_the_period() -> None:
    def top(aircraft: int, score: float) -> SimpleNamespace:
        return SimpleNamespace(
            aircraft_id=aircraft,
            aircraft_public_id=f"a{aircraft}",
            icao24="3c6444",
            registration="G-BTGO" if aircraft == 1 else None,
            aircraft_type="P28A" if aircraft == 1 else None,
            flight_public_id=f"f{aircraft}",
            scored_at=NOW,
            score=score,
            factor="HEADING",
        )

    session = MagicMock()
    session.execute = AsyncMock(
        side_effect=[
            result([SimpleNamespace(threshold=99.9, is_active=True)]),
            result([(1, "IA", NOW, "REAL", None)]),
            # Aircraft, bin and number of scores.
            result([(1, 0, 60), (2, 0, 40), (3, 4, 15), (4, 4, 5)]),
            result([top(2, 100.0), top(1, 99.97)]),
        ]
    )

    comparison = await AnomalyService(session).comparison(
        NOW - timedelta(hours=1), NOW, DataMode.REPLAY
    )

    assert comparison.threshold == 99.9
    assert (comparison.scored_windows, comparison.scored_aircraft) == (120, 4)
    assert [item.count for item in comparison.histogram] == [100, 0, 0, 0, 20]
    assert [item.score for item in comparison.top] == [100.0, 99.97]
    assert [item.verdict for item in comparison.top] == [None, "REAL"]
    [consistent] = comparison.top_consistent
    assert (consistent.registration, consistent.aircraft_type) == ("G-BTGO", "P28A")
    assert comparison.overlap.ai_only == 1


def test_the_verdict_of_a_moment_is_the_one_of_the_latest_alert_covering_it() -> None:
    def fact(minutes: int, verdict: str, ended: int | None) -> AlertFact:
        ended_at = None if ended is None else NOW + timedelta(minutes=ended)
        return AlertFact(1, "IA", NOW + timedelta(minutes=minutes), verdict, ended_at)

    alerts = [fact(0, "ERROR", 10), fact(5, "REAL", None)]

    assert AnomalyService.verdict_at(alerts, NOW + timedelta(minutes=1)) == "ERROR"
    assert AnomalyService.verdict_at(alerts, NOW + timedelta(minutes=8)) == "REAL"
    # Two minutes on either side of an episode still count as the same situation.
    assert AnomalyService.verdict_at(alerts, NOW - timedelta(minutes=2)) == "ERROR"
    assert AnomalyService.verdict_at(alerts, NOW - timedelta(minutes=3)) is None
    assert AnomalyService.verdict_at([fact(0, "ERROR", 1)], NOW + timedelta(minutes=4)) is None
    assert AnomalyService.verdict_at([], NOW) is None


async def test_the_scores_of_a_flight_stop_at_the_given_instant() -> None:
    session = MagicMock()
    session.scalar = AsyncMock(return_value=12)
    session.execute = AsyncMock(return_value=result([(NOW, 12.5, "SPEED")]))

    [point] = await AnomalyService(session).flight_scores("01JC0000000000000000000000", NOW)

    assert (point.at, point.score, point.factor) == (NOW, 12.5, "SPEED")
    assert '"DT_CALCUL" <=' in str(session.execute.await_args.args[0])


async def test_without_the_rule_there_is_no_threshold() -> None:
    session = MagicMock()
    session.execute = AsyncMock(return_value=result([]))

    assert await AnomalyService(session).rule() == (None, False)


class Savepoints:
    """A session that only knows how to open savepoints."""

    @asynccontextmanager
    async def begin_nested(self):
        yield


async def test_a_failing_module_never_stops_the_rules() -> None:
    broken = MagicMock()
    broken.annotate = AsyncMock(side_effect=RuntimeError("broken model"))
    broken.review = AsyncMock(side_effect=RuntimeError("broken model"))
    engine = RulesEngine(
        Savepoints(),  # type: ignore[arg-type]
        RuleRegistry([]),
        reader=MagicMock(),
        annotator=broken,
        reviewer=broken,
    )
    snapshots = [snapshot(1)]

    assert await engine._annotate(snapshots, DataMode.OPENSKY) == snapshots
    await engine._review(NOW, DataMode.OPENSKY)
    broken.review.assert_awaited_once()
    assert await engine._annotate([], DataMode.OPENSKY) == []
