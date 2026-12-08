from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class DetectionModelOut(Frozen):
    """A model that scores the traffic."""

    version: str
    algorithm: str
    data_from: datetime = Field(description="Start of the period of the training data")
    data_to: datetime = Field(description="End of the period of the training data")
    windows: int = Field(description="Number of flight windows used for the training")
    metrics: dict[str, Any] = Field(description="Results measured on data kept for the test")


class AnomalyStatusOut(Frozen):
    available: bool = Field(description="Whether a trained model is loaded")
    model: DetectionModelOut | None = None
    slow_model: DetectionModelOut | None = Field(
        default=None, description="Model of the slow aircraft (light aircraft, helicopters)"
    )
    verdict_metrics: dict[str, Any] | None = Field(
        default=None, description="Results of the classifier of measurement errors"
    )
    threshold: float | None = Field(default=None, description="Score above which `IA` alerts")
    rule_active: bool = False


class ScoreOut(Frozen):
    at: datetime = Field(description="Instant of the last report of the scored window")
    score: float = Field(description="0 to 100: share of ordinary windows less unusual than this")
    factor: str = Field(description="VERTICAL, SPEED, HEADING or PROFILE")


class FlightScoresOut(Frozen):
    flight_id: str
    threshold: float | None = None
    items: list[ScoreOut]


class RuleCountOut(Frozen):
    """Alerts of one rule over the period, with what the AI module thinks of their data."""

    rule_code: str
    alerts: int
    probable_errors: int = 0
    real: int = 0
    unsure: int = 0


class OverlapOut(Frozen):
    """How the model and the movement rules (R3 to R5) agree: two alerts of the same aircraft
    within `tolerance_seconds` of each other are about the same situation."""

    tolerance_seconds: int
    both: int = Field(description="Model alerts that a movement rule also raised")
    ai_only: int = Field(description="Model alerts without a movement rule")
    rules_only: int = Field(description="Movement rule alerts without a model alert")
    rules_only_errors: int = Field(
        description="Among them, those judged probable measurement errors"
    )


class ScoreBinOut(Frozen):
    lower: float
    upper: float
    count: int


class AnomalyOut(Frozen):
    """The most unusual moment of a flight over the period."""

    aircraft_id: str
    icao24: str
    registration: str | None = None
    aircraft_type: str | None = Field(default=None, description="ICAO type code, e.g. C172")
    flight_id: str
    at: datetime
    score: float
    factor: str
    verdict: str | None = Field(
        default=None,
        description="ERROR, REAL or UNSURE: the verdict on the data of the alert of `IA` raised "
        "at that moment; empty without such an alert",
    )


class ComparisonOut(Frozen):
    """UC-07: the rules and the model over the same period and the same traffic."""

    start: datetime
    end: datetime
    threshold: float | None
    scored_windows: int
    scored_aircraft: int
    rules: list[RuleCountOut]
    overlap: OverlapOut
    histogram: list[ScoreBinOut]
    top: list[AnomalyOut]
    top_consistent: list[AnomalyOut] = Field(
        default_factory=list,
        description="The same, among the moments whose alert of `IA` rests on consistent data",
    )


class AlertContextOut(Frozen):
    """What the AI module saw around an alert, whatever its rule."""

    alert_id: str
    flight_id: str | None = Field(description="ULID of the flight the alert was raised in")
    threshold: float | None = Field(description="Score above which `IA` alerts")
    score: ScoreOut | None = Field(description="The score of the aircraft nearest the alert")
    model: Literal["AIRLINER", "SLOW"] | None = Field(
        description="Which model gave that score: the airliners' one or the slow aircraft's one"
    )
    items: list[ScoreOut] = Field(
        description="Scores of the aircraft from 10 minutes before the alert to 5 minutes after"
    )
