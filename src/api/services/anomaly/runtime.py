"""Loads the trained models once and builds the rules engine that uses them."""

from functools import lru_cache
from typing import TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

from config.anomaly import AnomalySettings, settings
from core.logger import get_logger
from services.anomaly.artifacts import ArtifactError, ArtifactStore
from services.anomaly.judge import AlertReviewer
from services.anomaly.model import AnomalyModel
from services.anomaly.scorer import AnomalyScorer, ScoringThrottle
from services.anomaly.verdict import VerdictModel
from services.rules.engine import RulesEngine

logger = get_logger()

Model = TypeVar("Model", AnomalyModel, VerdictModel)


class AnomalyRuntime:
    """The models, and the state they keep from one evaluation to the next."""

    def __init__(
        self,
        model: AnomalyModel | None = None,
        verdict: VerdictModel | None = None,
        throttle: ScoringThrottle | None = None,
        slow: AnomalyModel | None = None,
    ) -> None:
        self.model = model
        self.slow = slow
        self.verdict = verdict
        self.throttle = throttle or ScoringThrottle()

    @classmethod
    def load(cls, config: AnomalySettings = settings) -> "AnomalyRuntime":
        throttle = ScoringThrottle(config.ANOMALY_SCORING_PERIOD_SECONDS)
        if not config.ANOMALY_ENABLED:
            logger.info("AI module disabled")
            return cls(throttle=throttle)
        store = ArtifactStore(config.ANOMALY_MODEL_DIR)
        return cls(
            cls._read(store, AnomalyModel),
            cls._read(store, VerdictModel),
            throttle,
            cls._read(store, AnomalyModel, AnomalyModel.SLOW_NAME),
        )

    @staticmethod
    def _read(store: ArtifactStore, kind: type[Model], name: str | None = None) -> Model | None:
        name = name or kind.NAME
        if not store.exists(name):
            logger.warning("AI module: no trained {} model in {}", name, store.directory)
            return None
        try:
            return kind.load(store.read(name))
        except ArtifactError:
            # The rules R1 to R5 must keep working whatever happens to the model (NF-04).
            logger.exception("AI module: the {} model cannot be loaded", name)
            return None

    def engine(self, session: AsyncSession) -> RulesEngine:
        return RulesEngine(
            session,
            annotator=None
            if self.model is None
            else AnomalyScorer(session, self.model, self.throttle, slow=self.slow),
            reviewer=None if self.verdict is None else AlertReviewer(session, self.verdict),
        )


@lru_cache(maxsize=1)
def runtime() -> AnomalyRuntime:
    return AnomalyRuntime.load()


def rules_engine(session: AsyncSession) -> RulesEngine:
    """The rules engine of the application, with the AI module when it has its models."""
    return runtime().engine(session)
