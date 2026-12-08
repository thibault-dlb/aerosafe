"""The AI module against a real PostgreSQL: scores, the rule IA, verdicts and the comparison.

Uses the session fixture of tests/integration/conftest.py, rolled back after each test.
"""

import math
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.data_mode import DataMode
from models import (
    Aircraft,
    Alert,
    AnomalyScore,
    DetectionModel,
    MeasurementVerdict,
    Observation,
    Rule,
)
from services.alerts.service import AlertFilters, AlertService
from services.anomaly.judge import AlertReviewer
from services.anomaly.runtime import AnomalyRuntime
from services.anomaly.service import AnomalyService
from services.anomaly.tracks import TrackReader
from services.collection.flight_grouper import FlightGrouper
from services.collection.normalizer import NormalizedState
from services.collection.store import ObservationStore
from tests import anomaly_support

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 9, 10, tzinfo=UTC)
SPEED = 200.0
PERIOD = 5


def flight(icao24: str, turn_rate: float = 0.0, turning_for: int = 60) -> list[NormalizedState]:
    """Six minutes of level flight to the east, reported every 5 s, that turns at the end."""
    states = []
    latitude, longitude, heading = 48.0, 2.0, 90.0
    for ago in range(360, -1, -PERIOD):
        if ago < turning_for:
            heading = (heading + turn_rate * PERIOD) % 360
        latitude += SPEED * PERIOD * math.cos(math.radians(heading)) / 111_195
        longitude += (
            SPEED
            * PERIOD
            * math.sin(math.radians(heading))
            / (111_195 * math.cos(math.radians(latitude)))
        )
        at = NOW - timedelta(seconds=ago)
        states.append(
            NormalizedState(
                icao24=icao24,
                callsign="AFR123",
                last_contact_at=at,
                position_at=at,
                latitude=latitude,
                longitude=longitude,
                altitude=Decimal("10000.0"),
                speed=Decimal(str(SPEED)),
                heading=Decimal(f"{heading:.2f}"),
                on_ground=False,
            )
        )
    return states


async def save(session: AsyncSession, states: list[NormalizedState]) -> None:
    store = ObservationStore(session, FlightGrouper(timedelta(minutes=30)))
    for item in states:
        await store.save([item])


@pytest.fixture
def module(tmp_path: Path) -> AnomalyRuntime:
    return AnomalyRuntime(
        anomaly_support.anomaly_model(tmp_path), anomaly_support.verdict_model(tmp_path)
    )


async def alerts_of(session: AsyncSession, icao24: str) -> dict[str, tuple[Alert, str | None]]:
    statement = (
        select(Rule.code, Alert, MeasurementVerdict.code)
        .join(Rule, Rule.id == Alert.rule_id)
        .join(Aircraft, Aircraft.id == Alert.aircraft_id)
        .outerjoin(MeasurementVerdict, MeasurementVerdict.id == Alert.verdict_id)
        .where(Aircraft.icao24 == icao24)
    )
    rows = (await session.execute(statement)).all()
    return {code: (alert, verdict) for code, alert, verdict in rows}


async def scores_of(session: AsyncSession, icao24: str) -> list[AnomalyScore]:
    statement = (
        select(AnomalyScore)
        .join(Aircraft, Aircraft.id == AnomalyScore.aircraft_id)
        .where(Aircraft.icao24 == icao24)
        .order_by(AnomalyScore.scored_at)
    )
    return list((await session.scalars(statement)).all())


async def test_a_straight_flight_gets_a_low_score_and_no_alert(
    session: AsyncSession, module: AnomalyRuntime
) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, flight(aircraft))

    await module.engine(session).evaluate(NOW)

    [score] = await scores_of(session, aircraft)
    assert score.score < 50
    assert score.scored_at == NOW
    assert "IA" not in await alerts_of(session, aircraft)
    versions = (await session.scalars(select(DetectionModel.version))).all()
    assert "test-model" in versions


async def test_a_tight_turn_raises_the_rule_ia_with_a_verdict(
    session: AsyncSession, module: AnomalyRuntime
) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, flight(aircraft, turn_rate=6.0))

    await module.engine(session).evaluate(NOW)

    alerts = await alerts_of(session, aircraft)
    alert, verdict = alerts["IA"]
    assert alert.observed_value > Decimal("99.9")
    assert alert.message.endswith("(heading)")
    assert verdict == "REAL"
    assert alert.error_probability < Decimal("0.2")
    assert alert.judged_at == NOW
    # R5 sees the same turn.
    assert alerts["R5"][1] == "REAL"


async def test_an_aircraft_is_scored_at_most_once_per_period(
    session: AsyncSession, module: AnomalyRuntime
) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, flight(aircraft))

    await module.engine(session).evaluate(NOW)
    await module.engine(session).evaluate(NOW + timedelta(seconds=PERIOD))
    # A second module, as after a restart of the API, asks for the same window again.
    again = AnomalyRuntime(module.model, module.verdict)
    await again.engine(session).evaluate(NOW + timedelta(seconds=2 * PERIOD))

    assert len(await scores_of(session, aircraft)) == 1


async def test_a_verdict_is_given_again_once_the_next_reports_are_there(
    session: AsyncSession, module: AnomalyRuntime
) -> None:
    aircraft = secrets.token_hex(3)
    states = flight(aircraft, turn_rate=6.0)
    await save(session, states)
    await module.engine(session).evaluate(NOW)
    later = NOW + timedelta(seconds=70)

    judged = await AlertReviewer(session, module.verdict).review(later, DataMode.OPENSKY)

    alert, _ = (await alerts_of(session, aircraft))["IA"]
    assert judged >= 1
    await session.refresh(alert)
    assert alert.judged_at == later
    assert await AlertReviewer(session, module.verdict).review(later, DataMode.OPENSKY) == 0


async def test_the_comparison_counts_the_alerts_and_the_scores(
    session: AsyncSession, module: AnomalyRuntime
) -> None:
    turning, straight = secrets.token_hex(3), secrets.token_hex(3)
    await save(session, flight(turning, turn_rate=6.0))
    await save(session, flight(straight))
    await module.engine(session).evaluate(NOW)
    service = AnomalyService(session)

    comparison = await service.comparison(
        NOW - timedelta(hours=1), NOW + timedelta(hours=1), DataMode.OPENSKY
    )

    counts = {rule.rule_code: rule for rule in comparison.rules}
    assert counts["IA"].alerts >= 1 and counts["IA"].real >= 1
    assert comparison.overlap.both >= 1
    assert comparison.scored_windows >= 2 and comparison.scored_aircraft >= 2
    assert sum(item.count for item in comparison.histogram) == comparison.scored_windows
    icao24s = [item.icao24 for item in comparison.top]
    assert icao24s.index(turning) < icao24s.index(straight)
    assert icao24s.count(turning) == 1
    # The opinion on the data of the alert of IA at that moment; none without such an alert.
    verdicts = {item.icao24: item.verdict for item in comparison.top}
    assert verdicts[turning] == "REAL" and verdicts[straight] is None
    consistent = [item.icao24 for item in comparison.top_consistent]
    assert turning in consistent and straight not in consistent

    top = next(item for item in comparison.top if item.icao24 == turning)
    [point] = await service.flight_scores(top.flight_id)
    assert point.factor == "HEADING"
    assert await service.flight_scores("01JC0000000000000000000000") is None


async def test_the_context_of_an_alert_gives_its_flight_and_the_scores_around_it(
    session: AsyncSession, module: AnomalyRuntime
) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, flight(aircraft, turn_rate=6.0))
    await module.engine(session).evaluate(NOW)
    service = AnomalyService(session)
    alerts = await alerts_of(session, aircraft)
    [flight_id] = {
        item.flight_id
        for item in (await service.comparison(NOW - timedelta(hours=1), NOW, DataMode.OPENSKY)).top
        if item.icao24 == aircraft
    }

    context = await service.alert_context(alerts["IA"][0].public_id)

    assert context is not None and context.flight_id == flight_id
    assert context.nearest is not None and context.nearest.score > 99.9
    assert context.version == "test-model"
    assert [score.at for score in context.scores] == [NOW]
    # Whatever its rule.
    other = await service.alert_context(alerts["R5"][0].public_id)
    assert other is not None and other.flight_id == flight_id
    # Before the score, as in a replay: the flight is still known from its reports.
    earlier = await service.alert_context(alerts["IA"][0].public_id, NOW - timedelta(seconds=1))
    assert earlier is not None and earlier.scores == [] and earlier.nearest is None
    assert earlier.flight_id == flight_id
    assert await service.alert_context("01JC0000000000000000000A99") is None


async def test_the_alerts_can_leave_out_the_doubtful_measurements(
    session: AsyncSession, module: AnomalyRuntime
) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, flight(aircraft, turn_rate=6.0))
    await module.engine(session).evaluate(NOW)
    alerts = AlertService(session)

    doubtful = await alerts.search(AlertFilters(icao24=aircraft, doubtful=True))
    others = await alerts.search(AlertFilters(icao24=aircraft, doubtful=False))
    every = await alerts.search(AlertFilters(icao24=aircraft))

    assert doubtful.total == 0
    assert others.total == every.total >= 2


async def test_the_reader_can_keep_one_report_every_few_seconds(session: AsyncSession) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, flight(aircraft))
    flight_id = await session.scalar(
        select(Observation.flight_id)
        .join(Aircraft, Aircraft.id == Observation.aircraft_id)
        .where(Aircraft.icao24 == aircraft)
        .limit(1)
    )
    reader = TrackReader(session)
    start, end = NOW - timedelta(minutes=10), NOW

    every_report = (await reader.of_flights([flight_id], start, end))[flight_id]
    thinned = (await reader.of_flights([flight_id], start, end, every=10))[flight_id]

    assert len(every_report.times) == 73
    assert len(thinned.times) == 37
    assert np.all(thinned.times % 10 == 0)
    assert np.isfinite(every_report.latitude).all()
    assert await reader.of_flights([], start, end) == {}
