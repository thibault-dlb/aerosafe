from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AwareDatetime
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.security import CurrentUser, RoleCode, require_role
from schemas.anomaly import (
    AnomalyStatusOut,
    ComparisonOut,
    DetectionModelOut,
    FlightScoresOut,
    OverlapOut,
)
from services.anomaly.model import AnomalyModel
from services.anomaly.runtime import AnomalyRuntime, runtime
from services.anomaly.service import TOLERANCE, AnomalyService
from services.replay.dependencies import Scope

router = APIRouter(prefix="/anomalies", tags=["anomalies"])

DEFAULT_PERIOD = timedelta(hours=24)
MAX_PERIOD = timedelta(days=31)


def get_anomaly_service(session: Annotated[AsyncSession, Depends(get_db)]) -> AnomalyService:
    return AnomalyService(session)


def get_runtime() -> AnomalyRuntime:
    """FastAPI dependency, overridden in tests."""
    return runtime()


Service = Annotated[AnomalyService, Depends(get_anomaly_service)]
Runtime = Annotated[AnomalyRuntime, Depends(get_runtime)]
# The comparison of the two approaches is the Supervisor's (UC-07).
Supervisor = Annotated[CurrentUser, Depends(require_role(RoleCode.SUPERVISOR))]


def described(model: AnomalyModel | None) -> DetectionModelOut | None:
    if model is None:
        return None
    card = model.card
    return DetectionModelOut(
        version=card.version,
        algorithm=card.algorithm,
        data_from=card.data_from,
        data_to=card.data_to,
        windows=card.windows,
        metrics=card.metrics,
    )


@router.get("/model", summary="Describe the anomaly models")
async def describe_model(
    service: Service, loaded: Runtime, _supervisor: Supervisor
) -> AnomalyStatusOut:
    """The models in use, how they were trained and what was measured on them."""
    threshold, active = await service.rule()
    return AnomalyStatusOut(
        available=loaded.model is not None,
        model=described(loaded.model),
        slow_model=described(loaded.slow),
        verdict_metrics=None if loaded.verdict is None else loaded.verdict.metrics,
        threshold=threshold,
        rule_active=active,
    )


@router.get("/scores", summary="Anomaly scores of a flight")
async def flight_scores(
    service: Service,
    _supervisor: Supervisor,
    scope: Scope,
    flight: Annotated[str, Query(min_length=26, max_length=26, description="ULID of the flight")],
) -> FlightScoresOut:
    """The score of the flight over time. With `source=replay`, up to the simulated instant."""
    threshold, _ = await service.rule()
    if scope.nothing_to_show:
        return FlightScoresOut(flight_id=flight, threshold=threshold, items=[])
    scores = await service.flight_scores(flight, scope.at)
    if scores is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Flight not found")
    return FlightScoresOut(flight_id=flight, threshold=threshold, items=scores)


@router.get("/comparison", summary="Compare the rules and the model over a period")
async def comparison(
    service: Service,
    _supervisor: Supervisor,
    scope: Scope,
    start: Annotated[
        AwareDatetime | None,
        Query(description="With a time zone. Default: `hours` before end"),
    ] = None,
    end: Annotated[
        AwareDatetime | None,
        Query(description="With a time zone. Default: now, or the simulated instant of a replay"),
    ] = None,
    hours: Annotated[
        int | None,
        Query(
            ge=1,
            le=MAX_PERIOD // timedelta(hours=1),
            description="Length of the period without `start`. Default: 24",
        ),
    ] = None,
) -> ComparisonOut:
    """Alerts of each rule, agreement between the rules and the model, distribution of the
    scores and the most unusual flights (UC-07)."""
    end = end or scope.at or datetime.now(UTC)
    # In a replay, what comes after the simulated instant has not happened yet.
    if scope.at is not None:
        end = min(end, scope.at)
    start = start or end - (DEFAULT_PERIOD if hours is None else timedelta(hours=hours))
    if start > end or end - start > MAX_PERIOD:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"The period must go forward and last {MAX_PERIOD.days} days at most",
        )
    if scope.nothing_to_show:
        return ComparisonOut(
            start=start,
            end=end,
            threshold=(await service.rule())[0],
            scored_windows=0,
            scored_aircraft=0,
            rules=[],
            overlap=OverlapOut(
                tolerance_seconds=int(TOLERANCE.total_seconds()),
                both=0,
                ai_only=0,
                rules_only=0,
                rules_only_errors=0,
            ),
            histogram=[],
            top=[],
        )
    return await service.comparison(start, end, scope.mode)
