"""The anomaly model: how unusual the last minutes of a flight are.

It is made of one or more members, trained with `scripts/ai/` on windows of ordinary flights:
- a *reconstruction* network rebuilds a window (or guesses its last steps); what it cannot
  rebuild is unlike anything it learnt;
- a *probabilistic* one also says how sure it is, and a deviation counts against that;
- *extremes* measures how far the statistics of the window are from their usual values.

Their errors are combined into one, then turned into a score from 0 to 100: the share of the
ordinary windows, kept aside from the training, that are less unusual than this one.

There are two such models: one learnt from airliners, one from slow aircraft. A score is always
read against aircraft that fly alike.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

import numpy as np

from services.anomaly.artifacts import Artifact, ArtifactError
from services.anomaly.features import (
    CHANNELS,
    Normaliser,
    Windows,
    WindowSpec,
    summarise,
)
from services.anomaly.network import Network

# Statistics per channel in `summarise`, before the context.
STATISTICS_PER_CHANNEL = 4
# Bounds of the log variance a probabilistic network announces, as in its training.
LOG_VARIANCE = (-6.0, 6.0)
# Another quantity this close to the first one: no single quantity explains the score.
SHARED_BLAME = 0.8


class Factor(StrEnum):
    """What explains a score most; the codes of `R_FACTEUR_ANOMALIE`."""

    VERTICAL = "VERTICAL"
    SPEED = "SPEED"
    HEADING = "HEADING"
    PROFILE = "PROFILE"


# In the order of `CHANNELS`, then everything else.
FACTORS = (Factor.VERTICAL, Factor.SPEED, Factor.HEADING, Factor.PROFILE)


@dataclass(frozen=True)
class Assessment:
    """The opinion of the model on one window."""

    score: float  # 0 to 100
    error: float
    factor: Factor


@dataclass(frozen=True)
class ModelCard:
    """What identifies a model and says how it was made."""

    version: str
    algorithm: str
    data_from: datetime
    data_to: datetime
    windows: int
    checksum: str
    metrics: dict


class Member(Protocol):
    def parts(self, windows: Windows, table: np.ndarray) -> np.ndarray:
        """The error of each window by factor, shape (windows, factors). Its largest value is
        the error of the member."""
        ...


class Reconstruction:
    def __init__(
        self,
        network: Network,
        inputs: np.ndarray,
        targets: np.ndarray,
        channel_scale: np.ndarray,
        top: int,
        scale: float,
    ) -> None:
        self.network = network
        self.inputs, self.targets = inputs, targets
        self.channel_scale = channel_scale
        self.top = top
        self.scale = scale

    def squared(self, table: np.ndarray) -> np.ndarray:
        """The squared error of each value the network gives back."""
        return (self.network.forward(table[:, self.inputs]) - table[:, self.targets]) ** 2

    def parts(self, windows: Windows, table: np.ndarray) -> np.ndarray:
        squared = self.squared(table).reshape(len(windows), len(CHANNELS), -1)
        if self.top:
            squared = np.sort(squared, axis=2)[:, :, -self.top :]
        channels = squared.mean(axis=2) / self.channel_scale / self.scale
        return np.column_stack([channels, np.zeros(len(windows))])


class Probabilistic(Reconstruction):
    """The network gives each value, then the logarithm of the variance it expects of it."""

    def squared(self, table: np.ndarray) -> np.ndarray:
        mean, log_variance = np.split(self.network.forward(table[:, self.inputs]), 2, axis=1)
        return (mean - table[:, self.targets]) ** 2 * np.exp(-np.clip(log_variance, *LOG_VARIANCE))


class Extremes:
    def __init__(
        self, median: np.ndarray, spread: np.ndarray, usual: np.ndarray, scale: float
    ) -> None:
        self.median, self.spread, self.usual = median, spread, usual
        self.scale = scale

    def parts(self, windows: Windows, table: np.ndarray) -> np.ndarray:
        distance = np.abs(summarise(windows) - self.median) / self.spread / self.usual
        edges = [STATISTICS_PER_CHANNEL * index for index in range(len(CHANNELS) + 1)]
        columns = [distance[:, start:stop] for start, stop in zip(edges, edges[1:], strict=False)]
        columns.append(distance[:, edges[-1] :])
        return np.column_stack([part.max(axis=1) for part in columns]) / self.scale


class AnomalyModel:
    NAME = "anomaly"
    # The model of the aircraft below `LEARNT_SPEED`.
    SLOW_NAME = "anomaly_slow"
    # Ground speed, in metres per second, from which a window belongs to the airliners' model.
    LEARNT_SPEED = 90.0

    def __init__(
        self,
        card: ModelCard,
        spec: WindowSpec,
        normaliser: Normaliser,
        members: list[Member],
        combine: str,
        calibration_errors: np.ndarray,
        calibration_levels: np.ndarray,
    ) -> None:
        if combine not in ("max", "mean"):
            raise ArtifactError(f"unknown combination '{combine}'")
        self.card = card
        self.spec = spec
        self.normaliser = normaliser
        self.members = members
        self.combine = combine
        self._errors = calibration_errors
        self._levels = calibration_levels

    @classmethod
    def fast(cls, windows: Windows, step_seconds: int) -> np.ndarray:
        """Which windows are of an aircraft that flies like an airliner.

        The history only holds airliners: the ordinary flying of a light aircraft or of a
        helicopter looks like nothing in it, and has its own model. The speed tells them apart,
        as no type is known in every source: half of the window or more above `LEARNT_SPEED`.
        The median, unlike a maximum, is not moved by the absurd speeds a source can start with.
        """
        # The speed at each step, going back from the latest one through the accelerations.
        lost = np.cumsum(windows.rates[:, 1, ::-1], axis=1) * step_seconds
        latest = windows.context[:, 1:2]
        speeds = np.concatenate([latest, latest - lost], axis=1)
        return np.median(speeds, axis=1) >= cls.LEARNT_SPEED

    @classmethod
    def load(cls, artifact: Artifact) -> "AnomalyModel":
        description, arrays = artifact.description, artifact.arrays
        try:
            card = ModelCard(
                version=description["version"],
                algorithm=description["algorithm"],
                data_from=datetime.fromisoformat(description["data_from"]),
                data_to=datetime.fromisoformat(description["data_to"]),
                windows=int(description["windows"]),
                checksum=artifact.checksum,
                metrics=description.get("metrics", {}),
            )
            members = [cls._member(member, arrays) for member in description["members"]]
            return cls(
                card,
                WindowSpec(**description["spec"]),
                Normaliser(
                    arrays["normaliser_mean"],
                    arrays["normaliser_scale"],
                    description.get("clip"),
                ),
                members,
                description["combine"],
                arrays["calibration_errors"],
                arrays["calibration_levels"],
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ArtifactError(f"incomplete anomaly model: {error}") from error

    @staticmethod
    def _member(description: dict, arrays: dict[str, np.ndarray]) -> Member:
        name = description["name"]
        own = {
            key.removeprefix(f"{name}_"): value
            for key, value in arrays.items()
            if key.startswith(f"{name}_")
        }
        scale = float(description["scale"])
        networks = {"reconstruction": Reconstruction, "probabilistic": Probabilistic}
        if description["kind"] in networks:
            return networks[description["kind"]](
                Network.from_arrays(own),
                own["inputs"],
                own["targets"],
                own["channel_scale"],
                int(description["top"]),
                scale,
            )
        if description["kind"] == "extremes":
            return Extremes(own["median"], own["spread"], own["usual"], scale)
        raise ArtifactError(f"unknown kind of member '{description['kind']}'")

    def parts(self, windows: Windows) -> tuple[np.ndarray, np.ndarray]:
        """The error of each window, and its share by factor."""
        table = self.normaliser.transform(windows)
        parts = np.stack([member.parts(windows, table) for member in self.members])
        totals = parts.max(axis=2)
        if self.combine == "max":
            return totals.max(axis=0), parts.max(axis=0)
        return totals.mean(axis=0), parts.mean(axis=0)

    def score(self, errors: np.ndarray) -> np.ndarray:
        return np.interp(errors, self._errors, self._levels)

    def assess(self, windows: Windows) -> list[Assessment]:
        """One assessment per window. The windows must all be valid."""
        if not len(windows):
            return []
        errors, parts = self.parts(windows)
        scores = self.score(errors)
        return [
            Assessment(float(score), float(error), self._factor(part))
            for score, error, part in zip(scores, errors, parts, strict=True)
        ]

    @staticmethod
    def _factor(parts: np.ndarray) -> Factor:
        order = np.argsort(parts)[::-1]
        first, second = int(order[0]), int(order[1])
        if parts[second] >= SHARED_BLAME * parts[first]:
            return Factor.PROFILE
        return FACTORS[first]
