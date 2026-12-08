from pathlib import Path

from pydantic import Field

from config.base import CustomBaseSettings

# The trained models shipped with the application.
TRAINED_DIRECTORY = Path(__file__).resolve().parents[1] / "services" / "anomaly" / "trained"


class AnomalySettings(CustomBaseSettings):
    """Settings of the AI module (BF-15), read once at start-up."""

    # Without it, or without trained models, the rules R1 to R5 work as before.
    ANOMALY_ENABLED: bool = True
    ANOMALY_MODEL_DIR: Path = TRAINED_DIRECTORY
    # How often an aircraft is scored again, whatever the period of its source.
    ANOMALY_SCORING_PERIOD_SECONDS: int = Field(default=30, ge=5)


settings = AnomalySettings()
