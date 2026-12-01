"""SnapshotReader against a real PostgreSQL with the migrations applied.

Uses the session fixture of tests/integration/conftest.py, rolled back after each test.
"""

import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from core.data_mode import DataMode
from models import Aircraft, Observation
from services.collection.flight_grouper import FlightGrouper
from services.collection.normalizer import NormalizedState
from services.collection.store import ObservationStore
from services.rules.observations import SILENCE_LIMIT, SnapshotReader

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 9, 10, tzinfo=UTC)


def state(aircraft: str, seconds_ago: int) -> NormalizedState:
    at = NOW - timedelta(seconds=seconds_ago)
    return NormalizedState(
        icao24=aircraft,
        callsign="AFR123",
        last_contact_at=at,
        position_at=at,
        latitude=49.0,
        longitude=2.5,
        altitude=Decimal("10000.0"),
        speed=Decimal("230.00"),
        heading=Decimal("90.00"),
        on_ground=False,
    )


async def save(session: AsyncSession, mode: DataMode, aircraft: str, *seconds_ago: int) -> None:
    store = ObservationStore(session, FlightGrouper(timedelta(minutes=30)), mode)
    for ago in seconds_ago:
        await store.save([state(aircraft, ago)])


async def read(session: AsyncSession, mode: DataMode, aircraft: str) -> list:
    snapshots = await SnapshotReader(session).read(NOW, mode)
    return [snapshot for snapshot in snapshots if snapshot.icao24 == aircraft]


async def test_the_latest_point_and_the_one_ten_seconds_back_are_read(
    session: AsyncSession,
) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, DataMode.ADSBFI, aircraft, 30, 12, 7, 2)

    [snapshot] = await read(session, DataMode.ADSBFI, aircraft)

    assert snapshot.latest.last_contact_at == NOW - timedelta(seconds=2)
    # 7 s back is too close for the rates: the nearest point at least 10 s back is the one at 12 s.
    assert snapshot.previous is not None
    assert snapshot.previous.last_contact_at == NOW - timedelta(seconds=12)


async def test_an_aircraft_no_longer_heard_in_the_window_is_not_read(
    session: AsyncSession,
) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, DataMode.ADSBFI, aircraft, int(SILENCE_LIMIT.total_seconds()) + 60)

    assert await read(session, DataMode.ADSBFI, aircraft) == []


async def test_an_aircraft_of_another_source_is_not_read(session: AsyncSession) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, DataMode.OPENSKY, aircraft, 20)

    assert await read(session, DataMode.ADSBFI, aircraft) == []
    assert len(await read(session, DataMode.OPENSKY, aircraft)) == 1


async def test_a_deleted_aircraft_is_not_read(session: AsyncSession) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, DataMode.ADSBFI, aircraft, 20)
    await session.execute(
        update(Aircraft).where(Aircraft.icao24 == aircraft).values(deleted_at=NOW)
    )

    assert await read(session, DataMode.ADSBFI, aircraft) == []


async def test_a_deleted_observation_is_skipped_for_the_one_before(
    session: AsyncSession,
) -> None:
    aircraft = secrets.token_hex(3)
    await save(session, DataMode.ADSBFI, aircraft, 40, 5)
    await session.execute(
        update(Observation)
        .where(Observation.last_contact_at == NOW - timedelta(seconds=5))
        .where(Observation.aircraft_id == Aircraft.id, Aircraft.icao24 == aircraft)
        .values(deleted_at=NOW)
    )

    [snapshot] = await read(session, DataMode.ADSBFI, aircraft)

    assert snapshot.latest.last_contact_at == NOW - timedelta(seconds=40)
