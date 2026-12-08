from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from core.data_mode import DataMode
from core.security import CurrentUser, RoleCode, get_current_user
from main import app
from routes.v1.anomalies import get_anomaly_service, get_runtime, kind_of
from schemas.anomaly import ComparisonOut, OverlapOut, ScoreOut
from services.anomaly.runtime import AnomalyRuntime
from services.anomaly.service import AlertContext
from services.replay.dependencies import DataScope, get_scope
from tests import anomaly_support

T0 = datetime(2022, 8, 10, 12, 0, tzinfo=UTC)
FLIGHT = "01JC0000000000000000000F01"
ALERT = "01JC0000000000000000000A01"
SUPERVISOR = CurrentUser(id=7, public_id="01JC0000000000000000000U01", role=RoleCode.SUPERVISOR)
USER = CurrentUser(id=8, public_id="01JC0000000000000000000U02", role=RoleCode.USER)


class FakeAnomalyService:
    def __init__(self) -> None:
        self.period: tuple[datetime, datetime, DataMode] | None = None
        self.until: datetime | None = None

    async def rule(self) -> tuple[float, bool]:
        return 99.9, True

    async def flight_scores(self, flight_id: str, until: datetime | None = None):
        self.until = until
        if flight_id != FLIGHT:
            return None
        return [ScoreOut(at=T0, score=12.0, factor="SPEED")]

    async def alert_context(self, alert_id: str, until: datetime | None = None):
        self.until = until
        if alert_id != ALERT:
            return None
        score = ScoreOut(at=T0, score=99.95, factor="HEADING")
        return AlertContext(flight_id=FLIGHT, scores=[score], nearest=score, version="test-slow")

    async def comparison(self, start: datetime, end: datetime, mode: DataMode) -> ComparisonOut:
        self.period = (start, end, mode)
        return ComparisonOut(
            start=start,
            end=end,
            threshold=99.9,
            scored_windows=5,
            scored_aircraft=2,
            rules=[],
            overlap=OverlapOut(
                tolerance_seconds=120, both=1, ai_only=2, rules_only=3, rules_only_errors=1
            ),
            histogram=[],
            top=[],
        )


@pytest.fixture
def service() -> FakeAnomalyService:
    return FakeAnomalyService()


@pytest.fixture
async def client(
    service: FakeAnomalyService, tmp_path: Path
) -> AsyncGenerator[httpx.AsyncClient, None]:
    loaded = AnomalyRuntime(
        anomaly_support.anomaly_model(tmp_path),
        anomaly_support.verdict_model(tmp_path),
        slow=anomaly_support.slow_model(tmp_path),
    )

    async def current_user() -> CurrentUser:
        return SUPERVISOR

    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_anomaly_service] = lambda: service
    app.dependency_overrides[get_runtime] = lambda: loaded
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as session:
        yield session
    app.dependency_overrides.clear()


def scoped(mode: DataMode, at: datetime | None) -> None:
    app.dependency_overrides[get_scope] = lambda: DataScope(mode, at)


async def test_the_model_is_described(client: httpx.AsyncClient) -> None:
    body = (await client.get("/api/v1/anomalies/model")).json()

    assert body["available"] and body["rule_active"] and body["threshold"] == 99.9
    assert body["model"]["version"] == "test-model"
    assert body["slow_model"]["version"] == "test-slow"
    assert body["model"]["metrics"] == {"mean_detection": 0.5}
    assert body["verdict_metrics"] == {"accuracy": 1.0}


async def test_without_a_model_the_status_says_so(client: httpx.AsyncClient) -> None:
    app.dependency_overrides[get_runtime] = lambda: AnomalyRuntime()

    body = (await client.get("/api/v1/anomalies/model")).json()

    assert not body["available"] and body["model"] is None and body["verdict_metrics"] is None
    assert body["slow_model"] is None


async def test_the_scores_of_a_flight(
    client: httpx.AsyncClient, service: FakeAnomalyService
) -> None:
    response = await client.get(f"/api/v1/anomalies/scores?flight={FLIGHT}")

    assert response.json()["items"] == [
        {"at": "2022-08-10T12:00:00Z", "score": 12.0, "factor": "SPEED"}
    ]
    assert service.until is None
    unknown = await client.get("/api/v1/anomalies/scores?flight=01JC0000000000000000000F99")
    assert unknown.status_code == 404


async def test_the_context_of_an_alert(client: httpx.AsyncClient) -> None:
    body = (await client.get(f"/api/v1/anomalies/alerts/{ALERT}")).json()

    assert body["flight_id"] == FLIGHT and body["threshold"] == 99.9
    assert body["score"] == {"at": "2022-08-10T12:00:00Z", "score": 99.95, "factor": "HEADING"}
    # The version tells which of the loaded models gave the score.
    assert body["model"] == "SLOW"
    assert len(body["items"]) == 1
    unknown = await client.get("/api/v1/anomalies/alerts/01JC0000000000000000000A99")
    assert unknown.status_code == 404
    assert (await client.get("/api/v1/anomalies/alerts/short")).status_code == 422


async def test_the_context_of_an_alert_stops_at_the_replayed_instant(
    client: httpx.AsyncClient, service: FakeAnomalyService
) -> None:
    scoped(DataMode.REPLAY, T0)
    await client.get(f"/api/v1/anomalies/alerts/{ALERT}?source=replay")
    assert service.until == T0

    scoped(DataMode.REPLAY, None)
    body = (await client.get(f"/api/v1/anomalies/alerts/{ALERT}?source=replay")).json()
    assert body["items"] == [] and body["flight_id"] is None


def test_the_model_of_a_score_is_told_by_its_version(tmp_path: Path) -> None:
    loaded = AnomalyRuntime(
        anomaly_support.anomaly_model(tmp_path),
        anomaly_support.verdict_model(tmp_path),
        slow=anomaly_support.slow_model(tmp_path),
    )

    assert kind_of(loaded, "test-model") == "AIRLINER"
    assert kind_of(loaded, "test-slow") == "SLOW"
    assert kind_of(loaded, "an-older-model") is None
    assert kind_of(loaded, None) is None


async def test_a_replay_shows_nothing_after_its_instant(
    client: httpx.AsyncClient, service: FakeAnomalyService
) -> None:
    scoped(DataMode.REPLAY, T0)

    await client.get(f"/api/v1/anomalies/scores?flight={FLIGHT}&source=replay")
    body = (
        await client.get(
            "/api/v1/anomalies/comparison",
            params={"source": "replay", "end": (T0 + timedelta(days=1)).isoformat()},
        )
    ).json()

    assert service.until == T0
    assert service.period == (T0 - timedelta(hours=24), T0, DataMode.REPLAY)
    assert body["overlap"]["ai_only"] == 2


async def test_a_replay_that_never_started_is_empty(client: httpx.AsyncClient) -> None:
    scoped(DataMode.REPLAY, None)

    scores = await client.get(f"/api/v1/anomalies/scores?flight={FLIGHT}")
    comparison = await client.get("/api/v1/anomalies/comparison")

    assert scores.json()["items"] == []
    assert comparison.json()["scored_windows"] == 0


async def test_the_length_of_the_period_can_be_given_in_hours(
    client: httpx.AsyncClient, service: FakeAnomalyService
) -> None:
    scoped(DataMode.REPLAY, T0)

    await client.get("/api/v1/anomalies/comparison", params={"source": "replay", "hours": 1})

    assert service.period == (T0 - timedelta(hours=1), T0, DataMode.REPLAY)


@pytest.mark.parametrize(
    "period",
    [
        {"start": "2022-08-10T00:00:00Z", "end": "2022-08-09T00:00:00Z"},
        {"start": "2022-01-01T00:00:00Z", "end": "2022-08-09T00:00:00Z"},
        {"hours": 0},
        {"hours": 745},
    ],
)
async def test_a_period_must_go_forward_and_stay_short(
    client: httpx.AsyncClient, period: dict
) -> None:
    response = await client.get("/api/v1/anomalies/comparison", params=period)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "path", ["model", f"scores?flight={FLIGHT}", "comparison", f"alerts/{ALERT}"]
)
async def test_only_a_supervisor_sees_them(client: httpx.AsyncClient, path: str) -> None:
    async def current_user() -> CurrentUser:
        return USER

    app.dependency_overrides[get_current_user] = current_user

    response = await client.get(f"/api/v1/anomalies/{path}")

    assert response.status_code == 403
