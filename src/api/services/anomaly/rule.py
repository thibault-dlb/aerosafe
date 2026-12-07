from datetime import datetime

from services.rules.base import AircraftSnapshot, BusinessRule


class AnomalyRule(BusinessRule):
    """The rule `IA`: the anomaly score of the model is above the threshold.

    It reads the assessment the engine attached to the snapshot. Without one (no model, or too few
    reports to score the flight) it cannot be evaluated, and an open episode stays open.
    """

    code = "IA"
    unit = "score"
    label = "anomaly score"

    def observe(self, snapshot: AircraftSnapshot, now: datetime) -> float | None:
        return None if snapshot.anomaly is None else snapshot.anomaly.score

    def message(
        self, snapshot: AircraftSnapshot, value: float, threshold: float, triggered: bool
    ) -> str:
        comparison = "above" if triggered else "within"
        factor = "" if snapshot.anomaly is None else f" ({snapshot.anomaly.factor.lower()})"
        return (
            f"{self.code} {self.label} for {snapshot.icao24}: "
            f"{value:.2f} {comparison} the threshold of {threshold:g}{factor}"
        )
