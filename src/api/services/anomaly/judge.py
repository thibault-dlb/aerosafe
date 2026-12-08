"""Writes on each recent alert of movement whether its data looks wrong or real.

A first verdict is given as soon as the alert is raised. What the next reports show decides much
of it (a wrong value comes back, a manoeuvre goes on), so it is given once more a minute later.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager

from core.data_mode import DataMode
from models import Aircraft, Alert, MeasurementVerdict, Rule
from services.anomaly.evidence import AFTER_SECONDS, BEFORE_SECONDS
from services.anomaly.features import Track, WindowSpec
from services.anomaly.rule import AnomalyRule
from services.anomaly.tracks import TrackReader
from services.anomaly.verdict import Judgement, VerdictModel

# R1 and R2 are about silence: there is no value to doubt.
JUDGED_RULES = ("R3", "R4", "R5", "IA")
CONFIRM_AFTER = timedelta(seconds=AFTER_SECONDS)
# The rule IA scores minutes of flight: what made the score can be anywhere in them.
SCORED_SECONDS = WindowSpec().duration_seconds
# Past this age an alert is left as it is.
LOOKBACK = timedelta(minutes=10)


class AlertReviewer:
    def __init__(
        self, session: AsyncSession, model: VerdictModel, reader: TrackReader | None = None
    ) -> None:
        self._session = session
        self._model = model
        self._reader = reader or TrackReader(session)

    @staticmethod
    def pending_query(now: datetime, mode: DataMode) -> Select:
        """The alerts without a verdict, or whose verdict was given before the next reports."""
        return (
            select(Alert)
            .join(Rule, Rule.id == Alert.rule_id)
            .join(Aircraft, Aircraft.id == Alert.aircraft_id)
            .options(contains_eager(Alert.rule))
            .where(
                Rule.code.in_(JUDGED_RULES),
                mode.matches(Aircraft.source_id),
                Alert.deleted_at.is_(None),
                Alert.triggered_at > now - LOOKBACK,
                Alert.triggered_at <= now,
                or_(
                    Alert.verdict_id.is_(None),
                    and_(
                        Alert.judged_at < Alert.triggered_at + CONFIRM_AFTER,
                        Alert.triggered_at <= now - CONFIRM_AFTER,
                    ),
                ),
            )
        )

    async def review(self, now: datetime, mode: DataMode) -> int:
        """Judge the pending alerts at `now` and return how many got a verdict."""
        alerts = (await self._session.scalars(self.pending_query(now, mode))).all()
        if not alerts:
            return 0
        tracks = await self._reader.of_aircraft(
            list({alert.aircraft_id for alert in alerts}),
            min(alert.triggered_at for alert in alerts)
            - timedelta(seconds=SCORED_SECONDS + BEFORE_SECONDS),
            max(alert.triggered_at for alert in alerts) + CONFIRM_AFTER,
        )
        codes = dict(
            (
                await self._session.execute(select(MeasurementVerdict.code, MeasurementVerdict.id))
            ).all()
        )
        judged = 0
        for alert in alerts:
            track = tracks.get(alert.aircraft_id)
            if track is None:
                continue
            # The history holds what comes after the simulated instant: it has not happened yet.
            if not mode.is_live:
                track = self._until(track, now.timestamp())
            judgement = self._judge(alert, track)
            if judgement is None:
                continue
            alert.verdict_id = codes[judgement.code]
            alert.error_probability = Decimal(f"{judgement.error_probability:.3f}")
            alert.judged_at = now
            judged += 1
        await self._session.flush()
        return judged

    def _judge(self, alert: Alert, track: Track) -> Judgement | None:
        at = alert.triggered_at.timestamp()
        # R3 to R5 compare the latest report with the one before: the instant is the alert.
        if alert.rule.code != AnomalyRule.code:
            return self._model.judge(track, at)
        return self._model.judge_period(track, at - SCORED_SECONDS, at)

    @staticmethod
    def _until(track: Track, limit: float) -> Track:
        keep = track.times <= limit
        return Track(
            track.times[keep],
            track.altitude[keep],
            track.speed[keep],
            track.heading[keep],
            None if track.latitude is None else track.latitude[keep],
            None if track.longitude is None else track.longitude[keep],
        )
