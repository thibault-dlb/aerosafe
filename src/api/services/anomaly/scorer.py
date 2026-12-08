"""Gives the anomaly score of each aircraft in flight, and keeps it in `SCORE_ANOMALIE`.

The rules engine calls it before evaluating the rules: the score travels with the snapshot of the
aircraft, and the rule `IA` compares it with its threshold like any other rule.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.data_mode import DataMode
from models import AnomalyFactor, AnomalyScore, DetectionModel
from services.anomaly.features import WindowBuilder, Windows
from services.anomaly.model import AnomalyModel, Assessment
from services.anomaly.tracks import TrackReader
from services.rules.base import AircraftSnapshot

# The history reports every second; the model was trained on one report every 5 s.
HISTORY_STEP_SECONDS = 5
# The largest value of NB_ERREUR.
MAX_STORED_ERROR = 99_999_999.0


class ScoringThrottle:
    """Remembers when each aircraft was last scored: a live source reports every few seconds,
    but the last five minutes of a flight change little in that time."""

    def __init__(self, period_seconds: int = 30) -> None:
        self.period = timedelta(seconds=period_seconds)
        self._last: dict[tuple[DataMode, int], datetime] = {}

    def due(self, mode: DataMode, aircraft_id: int, at: datetime) -> bool:
        last = self._last.get((mode, aircraft_id))
        # An instant before the last one: the replay was restarted.
        return last is None or at < last or at - last >= self.period

    def mark(self, mode: DataMode, aircraft_id: int, at: datetime) -> None:
        self._last[(mode, aircraft_id)] = at
        if len(self._last) > 20_000:
            limit = at - timedelta(hours=1)
            self._last = {key: seen for key, seen in self._last.items() if seen >= limit}


class AnomalyScorer:
    def __init__(
        self,
        session: AsyncSession,
        model: AnomalyModel,
        throttle: ScoringThrottle,
        reader: TrackReader | None = None,
        slow: AnomalyModel | None = None,
    ) -> None:
        """`model` scores the aircraft that fly like airliners, `slow` the others. Without
        `slow`, those are not scored."""
        self._session = session
        self._model = model
        self._slow = slow
        self._throttle = throttle
        self._reader = reader or TrackReader(session)
        self._builder = WindowBuilder(model.spec)
        self._slow_builder = None if slow is None else WindowBuilder(slow.spec)

    async def annotate(
        self, snapshots: list[AircraftSnapshot], mode: DataMode
    ) -> list[AircraftSnapshot]:
        """The snapshots, with the assessment of the aircraft that could be scored now."""
        due = [
            snapshot
            for snapshot in snapshots
            if snapshot.airborne
            and snapshot.latest.flight_id is not None
            and self._throttle.due(mode, snapshot.aircraft_id, snapshot.latest.last_contact_at)
        ]
        if not due:
            return snapshots
        scored, windows = await self._windows(due, mode)
        if not scored:
            return snapshots
        assessments = self._assess(scored, windows)
        await self._store(scored, assessments)
        for snapshot, at, _ in scored:
            self._throttle.mark(mode, snapshot.aircraft_id, at)
        return [
            replace(snapshot, anomaly=assessments[snapshot.aircraft_id])
            if snapshot.aircraft_id in assessments
            else snapshot
            for snapshot in snapshots
        ]

    @staticmethod
    def _assess(scored: list[tuple], windows: list[Windows]) -> dict[int, Assessment]:
        """The assessment of each aircraft, by the model it goes to."""
        assessments = {}
        for model in dict.fromkeys(model for _, _, model in scored):
            mine = [index for index, (_, _, chosen) in enumerate(scored) if chosen is model]
            given = model.assess(Windows.concatenate([windows[index] for index in mine]))
            for index, assessment in zip(mine, given, strict=True):
                assessments[scored[index][0].aircraft_id] = assessment
        return assessments

    async def _windows(
        self, due: list[AircraftSnapshot], mode: DataMode
    ) -> tuple[list[tuple[AircraftSnapshot, datetime, AnomalyModel]], list[Windows]]:
        """The window that ends at the latest report of each aircraft that has enough of them,
        and the model that reads it."""
        spec = self._model.spec
        instants = [snapshot.latest.last_contact_at for snapshot in due]
        span = timedelta(seconds=spec.duration_seconds + spec.max_gap_seconds)
        tracks = await self._reader.of_flights(
            [snapshot.latest.flight_id for snapshot in due],
            min(instants) - span,
            max(instants),
            every=None if mode.is_live else HISTORY_STEP_SECONDS,
        )
        scored, windows = [], []
        for snapshot in due:
            track = tracks.get(snapshot.latest.flight_id)
            if track is None or len(track.times) < 2:
                continue
            # The track may stop a few seconds before the latest report (history), never after.
            limit = snapshot.latest.last_contact_at.timestamp()
            usable = track.times[track.times <= limit]
            if not len(usable):
                continue
            window = self._builder.build(track, np.array([usable[-1]]))
            if not window.valid[0]:
                continue
            at = datetime.fromtimestamp(usable[-1], UTC)
            model = self._model
            if not model.fast(window, model.spec.step_seconds)[0]:
                if self._slow is None:
                    # No point in reading this aircraft again before the next period.
                    self._throttle.mark(mode, snapshot.aircraft_id, at)
                    continue
                model = self._slow
                window = self._slow_builder.build(track, np.array([usable[-1]]))
            scored.append((snapshot, at, model))
            windows.append(window)
        return scored, windows

    async def _store(
        self,
        scored: list[tuple[AircraftSnapshot, datetime, AnomalyModel]],
        assessments: dict,
    ) -> None:
        model_ids = {
            model: await self._model_id(model)
            for model in dict.fromkeys(model for _, _, model in scored)
        }
        factors = dict(
            (await self._session.execute(select(AnomalyFactor.code, AnomalyFactor.id))).all()
        )
        rows = [
            {
                "aircraft_id": snapshot.aircraft_id,
                "flight_id": snapshot.latest.flight_id,
                "model_id": model_ids[model],
                "factor_id": factors[assessments[snapshot.aircraft_id].factor],
                "scored_at": at,
                "score": Decimal(f"{assessments[snapshot.aircraft_id].score:.3f}"),
                "error": Decimal(
                    f"{min(assessments[snapshot.aircraft_id].error, MAX_STORED_ERROR):.6f}"
                ),
            }
            for snapshot, at, model in scored
        ]
        # The same window can be asked twice, after a restart of the API.
        statement = insert(AnomalyScore).on_conflict_do_nothing(
            index_elements=[AnomalyScore.aircraft_id, AnomalyScore.scored_at],
            index_where=text("deleted_at IS NULL"),
        )
        await self._session.execute(statement, rows)

    async def _model_id(self, model: AnomalyModel) -> int:
        """The row of `MODELE_DETECTION` of a loaded model, created the first time."""
        card = model.card
        await self._session.execute(
            insert(DetectionModel)
            .values(
                version=card.version,
                algorithm=card.algorithm,
                data_from=card.data_from,
                data_to=card.data_to,
                windows=card.windows,
                checksum=card.checksum,
            )
            .on_conflict_do_nothing(index_elements=[DetectionModel.version])
        )
        statement = select(DetectionModel.id).where(DetectionModel.version == card.version)
        return (await self._session.execute(statement)).scalar_one()
