"""Files of the trained models, the anomaly model, the verdict model and the rule IA."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from config.anomaly import AnomalySettings
from services.anomaly.artifacts import Artifact, ArtifactError, ArtifactStore
from services.anomaly.features import Track, WindowBuilder, Windows
from services.anomaly.model import AnomalyModel, Assessment, Factor
from services.anomaly.rule import AnomalyRule
from services.anomaly.runtime import AnomalyRuntime
from services.anomaly.verdict import VerdictCode, VerdictModel
from services.rules.base import AircraftSnapshot, StateSample
from tests import anomaly_support as support

NOW = datetime(2026, 11, 9, 12, tzinfo=UTC)


def windows(vertical: float = 0.0, acceleration: float = 0.0, turn: float = 0.0) -> Windows:
    rates = np.zeros((1, 3, support.STEPS), dtype=np.float32)
    rates[0, 0, -3:] = vertical
    rates[0, 1, -3:] = acceleration
    rates[0, 2, -3:] = turn
    context = np.array([[10_000.0, 220.0]], dtype=np.float32)
    return Windows(rates, context, np.ones(1, dtype=bool))


def model(**changes) -> AnomalyModel:
    description = support.anomaly_description(**changes) | {"sha256": "0" * 64}
    return AnomalyModel.load(Artifact(description, support.anomaly_arrays()))


def test_a_stored_model_is_read_back(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    written = store.write("anomaly", support.anomaly_description(), support.anomaly_arrays())

    artifact = store.read("anomaly")

    assert store.exists("anomaly")
    assert artifact.checksum == written.checksum and len(artifact.checksum) == 64
    assert AnomalyModel.load(artifact).card.version == "test-model"


def test_a_changed_or_unreadable_file_is_refused(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    store.write("anomaly", support.anomaly_description(), support.anomaly_arrays())
    (tmp_path / "anomaly.npz").write_bytes(b"something else")

    with pytest.raises(ArtifactError, match="does not match"):
        store.read("anomaly")
    (tmp_path / "anomaly.json").write_text("{", encoding="utf-8")
    with pytest.raises(ArtifactError, match="cannot read"):
        store.read("anomaly")
    assert not store.exists("verdict")


def test_the_card_says_how_the_model_was_made() -> None:
    card = model().card

    assert (card.algorithm, card.windows) == ("largest rate", 1000)
    assert card.data_from == datetime(2022, 1, 1, tzinfo=UTC)
    assert card.metrics == {"mean_detection": 0.5}


def test_a_level_flight_scores_zero_and_a_turn_near_100() -> None:
    [calm] = model().assess(windows())
    [turning] = model().assess(windows(turn=6.0))

    assert calm.score == pytest.approx(0.0, abs=1e-3)
    assert turning.error == pytest.approx(6.0)
    assert turning.score > 99.9
    assert turning.factor is Factor.HEADING


@pytest.mark.parametrize(
    ("rates", "factor"),
    [
        ({"vertical": 9.0}, Factor.VERTICAL),
        ({"acceleration": 9.0}, Factor.SPEED),
        ({"turn": 9.0}, Factor.HEADING),
        ({"turn": 9.0, "vertical": 8.5}, Factor.PROFILE),
    ],
)
def test_the_factor_names_what_explains_the_score(rates: dict, factor: Factor) -> None:
    [assessment] = model().assess(windows(**rates))

    assert assessment.factor is factor


def test_no_window_gives_no_assessment() -> None:
    assert model().assess(windows().take(slice(0, 0))) == []


def reconstruction(combine: str) -> AnomalyModel:
    """Two members: the largest rate, and a network that rebuilds everything as zero, so that its
    error on a channel is the mean of the squared rates."""
    arrays = support.anomaly_arrays() | {
        "net_weight_0": np.zeros((90, support.COLUMNS), dtype=np.float32),
        "net_bias_0": np.zeros(90, dtype=np.float32),
        "net_inputs": np.arange(support.COLUMNS),
        "net_targets": np.arange(90),
        "net_channel_scale": np.ones(3, dtype=np.float32),
    }
    members = [
        {"name": "rates", "kind": "extremes", "scale": 1.0},
        {"name": "net", "kind": "reconstruction", "top": 3, "scale": 10.0},
    ]
    description = support.anomaly_description(combine=combine, members=members)
    return AnomalyModel.load(Artifact(description | {"sha256": ""}, arrays))


@pytest.mark.parametrize(("combine", "error"), [("max", 6.0), ("mean", 4.8)])
def test_the_members_are_combined(combine: str, error: float) -> None:
    # The extremes give 6, the network 6² / 10 = 3.6 over its 3 largest steps.
    [assessment] = reconstruction(combine).assess(windows(turn=6.0))

    assert assessment.error == pytest.approx(error)
    assert assessment.factor is Factor.HEADING


def test_a_deviation_counts_against_the_doubt_the_network_announces() -> None:
    def assessed(log_variance: float) -> float:
        arrays = {
            "net_weight_0": np.zeros((180, support.COLUMNS), dtype=np.float32),
            "net_bias_0": np.concatenate([np.zeros(90), np.full(90, log_variance)]),
            "net_inputs": np.arange(support.COLUMNS),
            "net_targets": np.arange(90),
            "net_channel_scale": np.ones(3, dtype=np.float32),
        }
        members = [{"name": "net", "kind": "probabilistic", "top": 3, "scale": 1.0}]
        description = support.anomaly_description(members=members) | {"sha256": ""}
        loaded = AnomalyModel.load(Artifact(description, support.anomaly_arrays() | arrays))
        return loaded.assess(windows(turn=6.0))[0].error

    assert assessed(0.0) == pytest.approx(36.0)
    assert assessed(float(np.log(4.0))) == pytest.approx(9.0)
    # The announced variance is bounded.
    assert assessed(50.0) == pytest.approx(36.0 * np.exp(-6.0))


@pytest.mark.parametrize(
    "changes",
    [
        {"combine": "median"},
        {"members": [{"name": "rates", "kind": "forest", "scale": 1.0}]},
        {"members": [{"name": "rates"}]},
    ],
)
def test_an_incomplete_model_is_refused(changes: dict) -> None:
    with pytest.raises(ArtifactError):
        model(**changes)


def verdict(**changes) -> VerdictModel:
    description = support.verdict_description(**changes) | {"sha256": ""}
    return VerdictModel.load(Artifact(description, support.verdict_arrays()))


def level_track() -> Track:
    times = np.arange(0.0, 301, 5)
    return Track(
        times,
        np.full(len(times), 10_000.0),
        np.full(len(times), 200.0),
        np.full(len(times), 90.0),
    )


def test_an_impossible_value_is_judged_an_error() -> None:
    track = level_track()
    track.altitude[30] = 500.0

    judgement = verdict().judge(track, 150.0)

    assert judgement is not None
    assert judgement.code is VerdictCode.ERROR
    assert judgement.error_probability > 0.99


def test_a_plausible_flight_is_judged_real() -> None:
    judgement = verdict().judge(level_track(), 150.0)

    assert judgement is not None and judgement.code is VerdictCode.REAL


def test_between_the_two_thresholds_nothing_is_decided() -> None:
    judgement = verdict(real_below=0.001).judge(level_track(), 150.0)

    assert judgement is not None and judgement.code is VerdictCode.UNSURE


def test_too_few_reports_give_no_judgement() -> None:
    assert verdict().judge(level_track(), 5000.0) is None


def test_a_verdict_model_of_other_clues_is_refused() -> None:
    with pytest.raises(ArtifactError, match="other clues"):
        verdict(clues=["something"])
    with pytest.raises(ArtifactError, match="incomplete"):
        VerdictModel.load(Artifact(support.verdict_description() | {"sha256": ""}, {}))


def settings(directory: Path, enabled: bool = True) -> AnomalySettings:
    return AnomalySettings(ANOMALY_MODEL_DIR=directory, ANOMALY_ENABLED=enabled)


def test_the_module_loads_the_models_of_its_directory(tmp_path: Path) -> None:
    loaded = AnomalyRuntime.load(settings(support.trained_directory(tmp_path, slow=True)))

    assert loaded.model is not None and loaded.verdict is not None
    assert loaded.slow is not None and loaded.slow.card.version == "test-slow"
    engine = loaded.engine(object())  # type: ignore[arg-type]
    assert engine._annotator is not None and engine._reviewer is not None


@pytest.mark.parametrize("enabled", [True, False])
def test_without_models_the_engine_works_as_before(tmp_path: Path, enabled: bool) -> None:
    directory = support.trained_directory(tmp_path) if not enabled else tmp_path

    loaded = AnomalyRuntime.load(settings(directory, enabled))

    assert loaded.model is None and loaded.verdict is None
    engine = loaded.engine(object())  # type: ignore[arg-type]
    assert engine._annotator is None and engine._reviewer is None


def test_a_broken_model_does_not_stop_the_application(tmp_path: Path) -> None:
    directory = support.trained_directory(tmp_path)
    description = json.loads((directory / "anomaly.json").read_text(encoding="utf-8"))
    description["sha256"] = "0" * 64
    (directory / "anomaly.json").write_text(json.dumps(description), encoding="utf-8")

    loaded = AnomalyRuntime.load(settings(directory))

    assert loaded.model is None and loaded.verdict is not None


def snapshot(anomaly: Assessment | None) -> AircraftSnapshot:
    sample = StateSample(NOW, NOW, 10_000.0, 220.0, 90.0, False, 1)
    return AircraftSnapshot(aircraft_id=1, icao24="3c6444", latest=sample, anomaly=anomaly)


def test_the_rule_ia_compares_the_score_with_its_threshold() -> None:
    rule = AnomalyRule()
    scored = snapshot(Assessment(99.95, 6.0, Factor.HEADING))

    outcome = rule.check(scored, 99.9, NOW)

    assert outcome is not None and outcome.triggered
    assert outcome.observed_value == 99.95
    assert outcome.message == (
        "IA anomaly score for 3c6444: 99.95 above the threshold of 99.9 (heading)"
    )
    assert rule.check(snapshot(None), 99.9, NOW) is None
    # Reports of ten minutes ago: nothing to say about now.
    assert rule.check(scored, 99.9, NOW + timedelta(minutes=10)) is None


@pytest.mark.parametrize(
    ("latest", "acceleration", "fast"),
    [
        (220.0, 0.0, True),  # an airliner
        (60.0, 0.0, False),  # a light aircraft or a helicopter
        (70.0, -0.2, True),  # an airliner slowing down to land: 130 m/s five minutes ago
        (70.0, -0.05, False),  # the same, long on its final approach
    ],
)
def test_the_speed_tells_which_model_reads_a_window(
    latest: float, acceleration: float, fast: bool
) -> None:
    window = windows()
    window.rates[0, 1] = acceleration
    window.context[0, 1] = latest

    assert AnomalyModel.fast(window, 10)[0] == fast


def test_an_absurd_speed_does_not_change_the_model() -> None:
    window = windows()
    window.context[0, 1] = 50.0
    window.rates[0, 1, 3], window.rates[0, 1, 4] = 15.0, -15.0  # 50, then 200, then 50 m/s

    assert not AnomalyModel.fast(window, 10)[0]


def test_the_windows_of_a_level_track_are_ordinary() -> None:
    built = WindowBuilder(model().spec).build(level_track(), np.array([300.0]))

    assert built.valid.all()
    assert model().assess(built)[0].score == pytest.approx(0.0, abs=1e-3)
