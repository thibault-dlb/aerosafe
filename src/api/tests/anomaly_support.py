"""Tiny models whose answers are known in advance, for the tests of the AI module."""

from pathlib import Path

import numpy as np

from services.anomaly.artifacts import ArtifactStore
from services.anomaly.evidence import EVIDENCE_NAMES
from services.anomaly.model import AnomalyModel
from services.anomaly.verdict import VerdictModel

STEPS = 30
COLUMNS = 3 * STEPS + 2


def anomaly_description(**changes) -> dict:
    """One member that reads the largest rate of the window: its error is that rate in m/s,
    m/s² or °/s, so a straight level flight scores 0 and a 6 °/s turn scores above 99.9."""
    description = {
        "version": "test-model",
        "algorithm": "largest rate",
        "data_from": "2022-01-01T00:00:00+00:00",
        "data_to": "2022-12-31T00:00:00+00:00",
        "windows": 1000,
        "spec": {"step_seconds": 10, "steps": STEPS, "max_gap_seconds": 60},
        "combine": "max",
        "members": [{"name": "rates", "kind": "extremes", "scale": 1.0}],
        "metrics": {"mean_detection": 0.5},
    }
    return description | changes


def anomaly_arrays() -> dict[str, np.ndarray]:
    usual = np.ones(14)
    usual[12:] = 1e12  # the altitude and speed of the context do not count
    return {
        "normaliser_mean": np.zeros(COLUMNS),
        "normaliser_scale": np.ones(COLUMNS),
        "calibration_levels": np.array([0.0, 50.0, 99.0, 99.9, 100.0]),
        "calibration_errors": np.array([0.0, 0.5, 2.0, 3.0, 40.0]),
        "rates_median": np.zeros(14),
        "rates_spread": np.ones(14),
        "rates_usual": usual,
    }


def verdict_description(**changes) -> dict:
    description = {
        "version": "test-verdict",
        "clues": list(EVIDENCE_NAMES),
        "error_above": 0.8,
        "real_below": 0.2,
        "metrics": {"accuracy": 1.0},
    }
    return description | changes


def verdict_arrays() -> dict[str, np.ndarray]:
    """A measurement error exactly when an altitude was rejected as impossible."""
    weight = np.zeros((1, len(EVIDENCE_NAMES)), dtype=np.float32)
    weight[0, EVIDENCE_NAMES.index("altitude_rejected")] = 10.0
    return {
        "mean": np.zeros(len(EVIDENCE_NAMES)),
        "scale": np.ones(len(EVIDENCE_NAMES)),
        "weight_0": weight,
        "bias_0": np.array([-5.0], dtype=np.float32),
    }


def trained_directory(directory: Path, slow: bool = False) -> Path:
    store = ArtifactStore(directory)
    store.write(AnomalyModel.NAME, anomaly_description(), anomaly_arrays())
    if slow:
        store.write(
            AnomalyModel.SLOW_NAME, anomaly_description(version="test-slow"), anomaly_arrays()
        )
    store.write(VerdictModel.NAME, verdict_description(), verdict_arrays())
    return directory


def anomaly_model(directory: Path) -> AnomalyModel:
    return AnomalyModel.load(ArtifactStore(trained_directory(directory)).read(AnomalyModel.NAME))


def slow_model(directory: Path) -> AnomalyModel:
    store = ArtifactStore(trained_directory(directory, slow=True))
    return AnomalyModel.load(store.read(AnomalyModel.SLOW_NAME))


def verdict_model(directory: Path) -> VerdictModel:
    return VerdictModel.load(ArtifactStore(trained_directory(directory)).read(VerdictModel.NAME))
