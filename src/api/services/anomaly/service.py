"""Reads the scores and compares the alerts of the model with those of the rules (UC-07)."""

from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Select, case, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from core.data_mode import DataMode
from models import (
    Aircraft,
    AircraftModel,
    Alert,
    AnomalyFactor,
    AnomalyScore,
    DetectionModel,
    Flight,
    MeasurementVerdict,
    Observation,
    Rule,
)
from schemas.anomaly import (
    AnomalyOut,
    ComparisonOut,
    OverlapOut,
    RuleCountOut,
    ScoreBinOut,
    ScoreOut,
)
from services.anomaly.verdict import VerdictCode

AI_RULE = "IA"
MOVEMENT_RULES = ("R3", "R4", "R5")
TOLERANCE = timedelta(minutes=2)
# The scores crowd near 100 for the rare cases: the bins are narrower there.
BIN_EDGES = (0.0, 50.0, 90.0, 99.0, 99.9, 100.0)
TOP_ANOMALIES = 20
# The flights among which those on consistent data are sought: most of the very highest scores
# come from wrong values.
TOP_CANDIDATES = TOP_ANOMALIES * 10
# The most unusual flights are sought among this many of the highest scores: a flight is scored
# every 30 s at most, so one of them needs more than four hours to hold 500 of these rows.
TOP_ROWS = TOP_ANOMALIES * 500
# The scores shown around an alert.
CONTEXT_BEFORE = timedelta(minutes=10)
CONTEXT_AFTER = timedelta(minutes=5)


@dataclass(frozen=True)
class AlertFact:
    """What the comparison needs to know of an alert."""

    aircraft_id: int
    rule_code: str
    triggered_at: datetime
    verdict: str | None = None
    ended_at: datetime | None = None


@dataclass(frozen=True)
class AlertContext:
    """The scores of an aircraft around one of its alerts."""

    flight_id: str | None
    scores: list[ScoreOut]
    # The score nearest the alert, and the version of the model that gave it.
    nearest: ScoreOut | None
    version: str | None


class AnomalyService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def rule(self) -> tuple[float | None, bool]:
        """Threshold of the rule `IA`, and whether it raises alerts."""
        statement = select(Rule.threshold, Rule.is_active).where(
            Rule.code == AI_RULE, Rule.deleted_at.is_(None)
        )
        row = (await self._session.execute(statement)).first()
        return (None, False) if row is None else (float(row.threshold), row.is_active)

    async def flight_scores(
        self, flight_id: str, until: datetime | None = None
    ) -> list[ScoreOut] | None:
        """The scores of a flight, oldest first; `None` when there is no such flight."""
        flight = await self._session.scalar(
            select(Flight.id).where(Flight.public_id == flight_id, Flight.deleted_at.is_(None))
        )
        if flight is None:
            return None
        statement = (
            select(AnomalyScore.scored_at, AnomalyScore.score, AnomalyFactor.code)
            .join(AnomalyFactor, AnomalyFactor.id == AnomalyScore.factor_id)
            .where(AnomalyScore.flight_id == flight, AnomalyScore.deleted_at.is_(None))
            .order_by(AnomalyScore.scored_at)
        )
        if until is not None:
            statement = statement.where(AnomalyScore.scored_at <= until)
        rows = (await self._session.execute(statement)).all()
        return [ScoreOut(at=at, score=float(score), factor=code) for at, score, code in rows]

    async def comparison(self, start: datetime, end: datetime, mode: DataMode) -> ComparisonOut:
        threshold, _ = await self.rule()
        facts = await self._alert_facts(start, end, mode)
        inside = [fact for fact in facts if start <= fact.triggered_at <= end]
        spread = (await self._session.execute(self.spread_query(start, end, mode))).all()
        histogram: Counter[int] = Counter()
        for _, index, count in spread:
            histogram[index] += count
        candidates = (await self._session.execute(self.top_query(start, end, mode))).all()
        alerts_of: dict[int, list[AlertFact]] = {}
        for fact in facts:
            if fact.rule_code == AI_RULE:
                alerts_of.setdefault(fact.aircraft_id, []).append(fact)
        top = [
            AnomalyOut(
                aircraft_id=row.aircraft_public_id,
                icao24=row.icao24,
                registration=row.registration,
                aircraft_type=row.aircraft_type,
                flight_id=row.flight_public_id,
                at=row.scored_at,
                score=float(row.score),
                factor=row.factor,
                verdict=self.verdict_at(alerts_of.get(row.aircraft_id, []), row.scored_at),
            )
            for row in candidates
        ]
        return ComparisonOut(
            start=start,
            end=end,
            threshold=threshold,
            scored_windows=histogram.total(),
            scored_aircraft=len({aircraft for aircraft, _, _ in spread}),
            rules=self.counts(inside),
            overlap=self.overlap(facts, start, end),
            histogram=[
                ScoreBinOut(lower=lower, upper=upper, count=histogram[index])
                for index, (lower, upper) in enumerate(zip(BIN_EDGES, BIN_EDGES[1:], strict=False))
            ],
            top=top[:TOP_ANOMALIES],
            top_consistent=[item for item in top if item.verdict == VerdictCode.REAL][
                :TOP_ANOMALIES
            ],
        )

    @staticmethod
    def verdict_at(alerts: list[AlertFact], at: datetime) -> str | None:
        """The verdict of the alert of `IA` whose episode covers `at`: the latest one raised."""
        covering = [
            alert
            for alert in alerts
            if alert.triggered_at <= at + TOLERANCE
            and (alert.ended_at is None or alert.ended_at >= at - TOLERANCE)
        ]
        latest = max(covering, key=lambda alert: alert.triggered_at, default=None)
        return None if latest is None else latest.verdict

    async def alert_context(
        self, alert_id: str, until: datetime | None = None
    ) -> AlertContext | None:
        """The scores of the aircraft around an alert; `None` when there is no such alert."""
        alert = (
            await self._session.execute(
                select(Alert.aircraft_id, Alert.triggered_at).where(
                    Alert.public_id == alert_id, Alert.deleted_at.is_(None)
                )
            )
        ).first()
        if alert is None:
            return None
        aircraft, at = alert
        last = at + CONTEXT_AFTER if until is None else min(at + CONTEXT_AFTER, until)
        statement = (
            select(
                AnomalyScore.scored_at,
                AnomalyScore.score,
                AnomalyFactor.code,
                Flight.public_id,
                DetectionModel.version,
            )
            .join(AnomalyFactor, AnomalyFactor.id == AnomalyScore.factor_id)
            .join(Flight, Flight.id == AnomalyScore.flight_id)
            .join(DetectionModel, DetectionModel.id == AnomalyScore.model_id)
            .where(
                AnomalyScore.aircraft_id == aircraft,
                AnomalyScore.deleted_at.is_(None),
                AnomalyScore.scored_at >= at - CONTEXT_BEFORE,
                AnomalyScore.scored_at <= last,
            )
            .order_by(AnomalyScore.scored_at)
        )
        rows = (await self._session.execute(statement)).all()
        scores = [ScoreOut(at=row[0], score=float(row[1]), factor=row[2]) for row in rows]
        nearest = min(rows, key=lambda row: abs(row[0] - at), default=None)
        if nearest is not None and abs(nearest[0] - at) > TOLERANCE:
            nearest = None
        flight = nearest[3] if nearest is not None else await self._flight_at(aircraft, at)
        return AlertContext(
            flight_id=flight,
            scores=scores,
            nearest=None
            if nearest is None
            else ScoreOut(at=nearest[0], score=float(nearest[1]), factor=nearest[2]),
            version=None if nearest is None else nearest[4],
        )

    async def _flight_at(self, aircraft: int, at: datetime) -> str | None:
        """The flight of the latest report of the aircraft at or before `at`."""
        statement = (
            select(Flight.public_id)
            .join(Observation, Observation.flight_id == Flight.id)
            .where(Observation.aircraft_id == aircraft, Observation.last_contact_at <= at)
            .order_by(Observation.last_contact_at.desc())
            .limit(1)
        )
        return await self._session.scalar(statement)

    async def _alert_facts(self, start: datetime, end: datetime, mode: DataMode) -> list[AlertFact]:
        """The alerts of the period, and those just around it, which can match one inside."""
        statement = (
            select(
                Alert.aircraft_id,
                Rule.code,
                Alert.triggered_at,
                MeasurementVerdict.code,
                Alert.episode_ended_at,
            )
            .join(Rule, Rule.id == Alert.rule_id)
            .join(Aircraft, Aircraft.id == Alert.aircraft_id)
            .outerjoin(MeasurementVerdict, MeasurementVerdict.id == Alert.verdict_id)
            .where(
                Alert.deleted_at.is_(None),
                Alert.triggered_at >= start - TOLERANCE,
                Alert.triggered_at <= end + TOLERANCE,
                mode.matches(Aircraft.source_id),
            )
        )
        return [AlertFact(*row) for row in (await self._session.execute(statement)).all()]

    @staticmethod
    def counts(facts: list[AlertFact]) -> list[RuleCountOut]:
        """Alerts per rule and per verdict, in the order of the rule codes, `IA` last."""
        totals = Counter(fact.rule_code for fact in facts)
        verdicts = Counter((fact.rule_code, fact.verdict) for fact in facts)
        return [
            RuleCountOut(
                rule_code=code,
                alerts=totals[code],
                probable_errors=verdicts[(code, VerdictCode.ERROR)],
                real=verdicts[(code, VerdictCode.REAL)],
                unsure=verdicts[(code, VerdictCode.UNSURE)],
            )
            for code in sorted(totals, key=lambda code: (code == AI_RULE, code))
        ]

    @staticmethod
    def overlap(facts: list[AlertFact], start: datetime, end: datetime) -> OverlapOut:
        def instants(codes: tuple[str, ...]) -> dict[int, list[datetime]]:
            found: dict[int, list[datetime]] = {}
            for fact in facts:
                if fact.rule_code in codes:
                    found.setdefault(fact.aircraft_id, []).append(fact.triggered_at)
            return {aircraft: sorted(times) for aircraft, times in found.items()}

        def matched(fact: AlertFact, others: dict[int, list[datetime]]) -> bool:
            times = others.get(fact.aircraft_id, [])
            first = bisect_left(times, fact.triggered_at - TOLERANCE)
            return first < len(times) and times[first] <= fact.triggered_at + TOLERANCE

        movement, model = instants(MOVEMENT_RULES), instants((AI_RULE,))
        inside = [fact for fact in facts if start <= fact.triggered_at <= end]
        by_model = [fact for fact in inside if fact.rule_code == AI_RULE]
        both = sum(matched(fact, movement) for fact in by_model)
        rules_only = [
            fact for fact in inside if fact.rule_code in MOVEMENT_RULES and not matched(fact, model)
        ]
        return OverlapOut(
            tolerance_seconds=int(TOLERANCE.total_seconds()),
            both=both,
            ai_only=len(by_model) - both,
            rules_only=len(rules_only),
            rules_only_errors=sum(fact.verdict == VerdictCode.ERROR for fact in rules_only),
        )

    @staticmethod
    def _scored(statement: Select, start: datetime, end: datetime, mode: DataMode) -> Select:
        return statement.join(Aircraft, Aircraft.id == AnomalyScore.aircraft_id).where(
            AnomalyScore.deleted_at.is_(None),
            AnomalyScore.scored_at >= start,
            AnomalyScore.scored_at <= end,
            mode.matches(Aircraft.source_id),
        )

    def spread_query(self, start: datetime, end: datetime, mode: DataMode) -> Select:
        """The number of scores of each aircraft in each bin: one reading of the scores gives
        both the totals and the histogram, over millions of rows."""
        bin_index = case(
            *[(AnomalyScore.score < upper, index) for index, upper in enumerate(BIN_EDGES[1:-1])],
            else_=len(BIN_EDGES) - 2,
        ).label("bin")
        statement = select(
            AnomalyScore.aircraft_id, bin_index, func.count(AnomalyScore.id)
        ).group_by(AnomalyScore.aircraft_id, bin_index)
        return self._scored(statement, start, end, mode)

    def top_query(self, start: datetime, end: datetime, mode: DataMode) -> Select:
        """The highest score of each flight, then the flights with the highest ones."""
        highest = (
            self._scored(
                select(
                    AnomalyScore.flight_id.label("flight_id"),
                    AnomalyScore.aircraft_id.label("aircraft_id"),
                    AnomalyScore.factor_id.label("factor_id"),
                    AnomalyScore.scored_at.label("scored_at"),
                    AnomalyScore.score.label("score"),
                    AnomalyScore.error.label("error"),
                ),
                start,
                end,
                mode,
            )
            .order_by(AnomalyScore.error.desc())
            .limit(TOP_ROWS)
            .subquery("highest")
        )
        best = (
            select(highest)
            .ext(distinct_on(highest.c.flight_id))
            .order_by(highest.c.flight_id, highest.c.error.desc())
            .subquery("best")
        )
        return (
            select(
                best.c.aircraft_id,
                Aircraft.public_id.label("aircraft_public_id"),
                Aircraft.icao24,
                Aircraft.registration,
                AircraftModel.code.label("aircraft_type"),
                Flight.public_id.label("flight_public_id"),
                best.c.scored_at,
                best.c.score,
                AnomalyFactor.code.label("factor"),
            )
            .select_from(best)
            .join(Aircraft, Aircraft.id == best.c.aircraft_id)
            .outerjoin(AircraftModel, AircraftModel.id == Aircraft.model_id)
            .join(Flight, Flight.id == best.c.flight_id)
            .join(AnomalyFactor, AnomalyFactor.id == best.c.factor_id)
            # Scores stop at 100, the errors behind them do not.
            .order_by(best.c.error.desc())
            .limit(TOP_CANDIDATES)
        )
