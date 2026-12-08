"""Says whether what raised an alert comes from a measurement error or from the aircraft.

A small network reads the clues of `evidence.py`. It was trained on real flights in which errors
and manoeuvres of known nature were added (`scripts/ai/verdict_lab.py`). It never removes an
alert: it says how much the data behind it can be trusted.
"""

from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from services.anomaly.artifacts import Artifact, ArtifactError
from services.anomaly.evidence import EVIDENCE_NAMES, EvidenceExtractor
from services.anomaly.features import Track
from services.anomaly.network import Network

# The clues are scaled, then clipped, as in training.
CLIP = 8.0


class VerdictCode(StrEnum):
    """The codes of `R_VERDICT_MESURE`."""

    ERROR = "ERROR"
    REAL = "REAL"
    UNSURE = "UNSURE"


@dataclass(frozen=True)
class Judgement:
    code: VerdictCode
    error_probability: float


class VerdictModel:
    NAME = "verdict"

    def __init__(
        self,
        network: Network,
        mean: np.ndarray,
        scale: np.ndarray,
        error_above: float,
        real_below: float,
        extractor: EvidenceExtractor | None = None,
        metrics: dict | None = None,
    ) -> None:
        self._network = network
        self._mean, self._scale = mean, scale
        self._error_above, self._real_below = error_above, real_below
        self._extractor = extractor or EvidenceExtractor()
        self.metrics = metrics or {}

    @classmethod
    def load(cls, artifact: Artifact) -> "VerdictModel":
        description, arrays = artifact.description, artifact.arrays
        try:
            if tuple(description["clues"]) != EVIDENCE_NAMES:
                raise ArtifactError("the verdict model was trained on other clues")
            return cls(
                Network.from_arrays(arrays),
                arrays["mean"],
                arrays["scale"],
                float(description["error_above"]),
                float(description["real_below"]),
                metrics=description.get("metrics", {}),
            )
        except (KeyError, ValueError) as error:
            raise ArtifactError(f"incomplete verdict model: {error}") from error

    def probability(self, clues: np.ndarray) -> np.ndarray:
        """Probability of a measurement error, one per row of clues."""
        scaled = np.clip((clues - self._mean) / self._scale, -CLIP, CLIP)
        logits = self._network.forward(scaled)[:, 0]
        return 1.0 / (1.0 + np.exp(-np.clip(logits, -50, 50)))

    def judge_period(self, track: Track, start: float, end: float) -> Judgement | None:
        """The verdict on a score that covers `start` to `end`, given where the flight departs
        the most there."""
        return self.judge(track, self._extractor.sharpest_instant(track, start, end))

    def judge(self, track: Track, at: float) -> Judgement | None:
        """The verdict on what happened at `at`, or `None` with too few reports to say."""
        evidence = self._extractor.extract(track, at)
        if evidence is None:
            return None
        probability = float(self.probability(evidence.values[None])[0])
        if probability >= self._error_above:
            code = VerdictCode.ERROR
        elif probability <= self._real_below:
            code = VerdictCode.REAL
        else:
            code = VerdictCode.UNSURE
        return Judgement(code, probability)
