from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from core.data_mode import DataMode


class CoverageZone(Protocol):
    """The area a live source covers, as the rules need it: how far a point is from its edge."""

    def distance_to_edge_km(self, latitude: float, longitude: float) -> float: ...


class Assessment(Protocol):
    """The opinion of the anomaly model on the last minutes of a flight."""

    score: float
    factor: str


class SnapshotAnnotator(Protocol):
    """Adds to the snapshots what a rule cannot compute from two observations."""

    async def annotate(
        self, snapshots: list["AircraftSnapshot"], mode: DataMode
    ) -> list["AircraftSnapshot"]: ...


class AlertReviewing(Protocol):
    """Completes the recent alerts once the rules were evaluated."""

    async def review(self, now: datetime, mode: DataMode) -> int: ...


@dataclass(frozen=True)
class StateSample:
    """One stored observation of an aircraft, reduced to what the rules read.

    Values are in metres, metres per second and degrees, whatever the source.
    A missing value means the source did not send it.
    """

    last_contact_at: datetime
    position_at: datetime | None
    altitude: float | None
    speed: float | None
    heading: float | None
    on_ground: bool
    flight_id: int | None
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True)
class AircraftSnapshot:
    """What the engine knows about one aircraft at evaluation time.

    `previous` is the observation just before `latest` in the same flight, or empty when
    `latest` belongs to no flight or is the first of its flight (D-06).
    `latest_with_position` is the latest observation that has a position, used by R2.
    `near_edge` says that this position is close to the edge of the area of the source: an
    aircraft that stops being heard there has probably left the area, so R1 and R2 say nothing.
    `anomaly` is the assessment of the anomaly model, when it scored the aircraft this time.
    """

    aircraft_id: int
    icao24: str
    latest: StateSample
    previous: StateSample | None = None
    latest_with_position: StateSample | None = None
    near_edge: bool = False
    anomaly: Assessment | None = None

    @property
    def airborne(self) -> bool:
        return not self.latest.on_ground


@dataclass(frozen=True)
class RuleOutcome:
    """Result of one rule for one aircraft: the observed value and whether it triggers."""

    observed_value: float
    triggered: bool
    message: str


class BusinessRule(ABC):
    """A business rule. Each rule is a separate class, so adding one changes no other (NF-06)."""

    code: str
    unit: str
    label: str
    # Whether the rule means something on replayed traffic. The dataset has no contact time
    # apart from the position time, so a delay since the last message is always zero there.
    evaluated_in_replay: bool = True

    def check(
        self, snapshot: AircraftSnapshot, threshold: float, now: datetime
    ) -> RuleOutcome | None:
        """Evaluate the rule. `None` means it cannot be evaluated for this aircraft now."""
        if not snapshot.airborne:
            return None
        value = self.observe(snapshot, now)
        if value is None:
            return None
        triggered = self.exceeds(value, threshold)
        return RuleOutcome(
            observed_value=round(value, 3),
            triggered=triggered,
            message=self.message(snapshot, value, threshold, triggered),
        )

    @abstractmethod
    def observe(self, snapshot: AircraftSnapshot, now: datetime) -> float | None:
        """Compute the observed value, or `None` when the data does not allow it."""

    def exceeds(self, value: float, threshold: float) -> bool:
        """Whether the observed value is beyond the threshold. By default, above it."""
        return value > threshold

    def message(
        self, snapshot: AircraftSnapshot, value: float, threshold: float, triggered: bool
    ) -> str:
        comparison = "above" if triggered else "within"
        return (
            f"{self.code} {self.label} for {snapshot.icao24}: "
            f"{value:.1f} {self.unit} {comparison} the threshold of {threshold:g} {self.unit}"
        )
