from datetime import datetime, timedelta

from services.rules.base import AircraftSnapshot, BusinessRule

# A score older than this says nothing about now: after a restart of the API, aircraft last heard
# up to half an hour ago are read, and scored, again.
FRESHNESS = timedelta(seconds=120)


class AnomalyRule(BusinessRule):
    """The rule `IA`: the anomaly score of the model is above the threshold.

    It reads the assessment the engine attached to the snapshot. Without one (no model, an
    aircraft the model does not know, too few reports to score the flight) or with an old one, it
    cannot be evaluated, and an open episode stays open.
    """

    code = "IA"
    unit = "score"
    label = "anomaly score"

    def observe(self, snapshot: AircraftSnapshot, now: datetime) -> float | None:
        if snapshot.anomaly is None or now - snapshot.latest.last_contact_at > FRESHNESS:
            return None
        return snapshot.anomaly.score

    def message(
        self, snapshot: AircraftSnapshot, value: float, threshold: float, triggered: bool
    ) -> str:
        comparison = "above" if triggered else "within"
        factor = "" if snapshot.anomaly is None else f" ({snapshot.anomaly.factor.lower()})"
        return (
            f"{self.code} {self.label} for {snapshot.icao24}: "
            f"{value:.2f} {comparison} the threshold of {threshold:g}{factor}"
        )
