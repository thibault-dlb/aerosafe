"""Reads the recent reports of flights from `OBSERVATION`, as the tracks the models read."""

from datetime import datetime

import numpy as np
from sqlalchemy import BigInteger, Select, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import Observation
from services.anomaly.features import Track


class TrackReader:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def query(
        column, ids: list[int], start: datetime, end: datetime, every: int | None = None
    ) -> Select:
        """The airborne reports of the given flights or aircraft (`column`) in a period.

        Each is found through its index (`ID_VOL` or `ID_AERONEF`, then the contact time). `every`
        keeps one report out of `every` seconds, for the history, which has one per second.
        """
        statement = (
            select(
                column.label("owner"),
                func.extract("epoch", Observation.last_contact_at).label("at"),
                Observation.altitude,
                Observation.speed,
                Observation.heading,
                func.ST_Y(Observation.position).label("latitude"),
                func.ST_X(Observation.position).label("longitude"),
                func.extract("epoch", Observation.position_at).label("positioned_at"),
            )
            .where(
                column.in_(ids),
                Observation.last_contact_at > start,
                Observation.last_contact_at <= end,
                Observation.on_ground.is_(False),
                Observation.deleted_at.is_(None),
            )
            .order_by(column, Observation.last_contact_at)
        )
        if every:
            contact = func.extract("epoch", Observation.last_contact_at)
            statement = statement.where(func.mod(cast(func.floor(contact), BigInteger), every) == 0)
        return statement

    async def of_flights(
        self, flight_ids: list[int], start: datetime, end: datetime, every: int | None = None
    ) -> dict[int, Track]:
        return await self._read(Observation.flight_id, flight_ids, start, end, every)

    async def of_aircraft(
        self, aircraft_ids: list[int], start: datetime, end: datetime
    ) -> dict[int, Track]:
        return await self._read(Observation.aircraft_id, aircraft_ids, start, end, None)

    async def _read(
        self, column, ids: list[int], start: datetime, end: datetime, every: int | None
    ) -> dict[int, Track]:
        if not ids:
            return {}
        rows = (await self._session.execute(self.query(column, ids, start, end, every))).all()
        grouped: dict[int, list] = {}
        for row in rows:
            grouped.setdefault(row.owner, []).append(row)
        return {owner: self.track(reports) for owner, reports in grouped.items()}

    @staticmethod
    def track(reports: list) -> Track:
        """The reports of one flight, oldest first. A position repeated from the previous report
        says nothing new about where the aircraft is: it counts as missing."""

        def column(name: str) -> np.ndarray:
            values = (getattr(report, name) for report in reports)
            return np.array([np.nan if v is None else float(v) for v in values])

        positioned = column("positioned_at")
        stale = np.append(False, positioned[1:] == positioned[:-1])
        latitude, longitude = column("latitude"), column("longitude")
        latitude[stale] = np.nan
        longitude[stale] = np.nan
        return Track(
            column("at"),
            column("altitude"),
            column("speed"),
            column("heading"),
            latitude,
            longitude,
        )
