# /// script
# requires-python = "==3.11.*"
# dependencies = [
#     "torch==2.7.1+cu128",
#     "numpy>=2.0",
#     "scikit-learn>=1.6",
#     "duckdb>=1.1",
# ]
#
# [[tool.uv.index]]
# name = "pytorch"
# url = "https://download.pytorch.org/whl/cu128"
# explicit = true
#
# [tool.uv.sources]
# torch = { index = "pytorch" }
# ///
"""Train the chosen detector, calibrate its scores and write it for the application.

    uv run scripts/ai/export_model.py --detector "mean of autoencoder 8 + robust z-score"

The names are those of `lab.py`, whose report gives the metrics stored with the model. The
application applies the model with numpy: this script checks that it gives the same errors as
PyTorch before writing anything.
"""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import lab
import numpy as np
from dataset import ROOT, WindowBuilder, sample_windows
from detectors import Ensemble
from lab import TRAIN_MONTHS, candidates

from services.anomaly.artifacts import Artifact, ArtifactStore
from services.anomaly.features import Normaliser, WindowSpec
from services.anomaly.model import AnomalyModel

TRAINED = ROOT / "src" / "api" / "services" / "anomaly" / "trained"
# Percentiles of the calibration errors: finer where the thresholds are.
LEVELS = np.concatenate(
    [
        np.arange(0.0, 99.0, 1.0),
        np.arange(99.0, 99.9, 0.1),
        np.arange(99.9, 99.99, 0.01),
        [99.99, 99.995, 99.999, 100.0],
    ]
)


def chosen(name: str, epochs: int) -> tuple[list, list, str]:
    """The detectors to fit (members first), the ensemble members and how they combine."""
    available = {detector.name: detector for detector in candidates(epochs)}
    if name not in available:
        raise SystemExit(f"unknown detector '{name}', choose among {list(available)}")
    detector = available[name]
    if isinstance(detector, Ensemble):
        return [*detector.members, detector], detector.members, detector.how
    return [detector], [detector], "max"


def description_of(members: list, scales: list[float]) -> tuple[list[dict], dict]:
    described, arrays = [], {}
    for index, (member, scale) in enumerate(zip(members, scales, strict=True)):
        description, own = member.export(scale)
        name = f"member{index}"
        described.append({"name": name} | description)
        arrays |= {f"{name}_{key}": value for key, value in own.items()}
    return described, arrays


# The names of the anomalies of `scenarios.py`, such as "descent 12 m/s, 60 s".
SCENARIO = re.compile(r"^(?P<what>.+?) [±+]?(?P<amount>-?[0-9.]+)[^,]*, (?P<seconds>[0-9]+) s$")


def described(scenario: str) -> dict:
    """An anomaly as the interface names it in its own language."""
    match = SCENARIO.match(scenario)
    if match is None:
        raise SystemExit(f"unexpected name of anomaly '{scenario}'")
    what, amount = match["what"], float(match["amount"])
    kinds = {"speed": "acceleration" if amount > 0 else "deceleration", "altitude swings": "swings"}
    return {
        "kind": kinds.get(what, what),
        "amount": abs(amount),
        "seconds": int(match["seconds"]),
    }


def metrics_of(report_path: Path, name: str) -> dict:
    """The part of the lab report shown with the model."""
    if not report_path.exists():
        return {}
    report = json.loads(report_path.read_text(encoding="utf-8"))
    result = report["detectors"][name]

    def mean(values: dict) -> float:
        return round(float(np.mean(list(values.values()))), 3)

    return {
        "test_data": "August 2022, never used for the training",
        "false_alarms_per_hour": {
            "model": round(result["false_alarms_per_hour"], 3),
            "rules_r3_r5": round(report["rules"]["false_alarms_per_hour"], 3),
            "rules_r3_r5_on_raw_reports": round(report["rules"]["false_alarms_per_hour_raw"], 3),
        },
        "mean_detection": {
            "model": mean(result["detection"]),
            "rules_r3_r5": mean(report["rules"]["detection"]),
            "model_30s_reports": mean(result["detection_30s"]),
        },
        "detection": [
            described(anomaly)
            | {
                "model": round(value, 3),
                "rules_r3_r5": round(report["rules"]["detection"][anomaly], 3),
            }
            for anomaly, value in result["detection"].items()
        ],
    }


def main(args: argparse.Namespace) -> None:
    lab.STEPS = args.steps
    Normaliser.CLIP = args.clip
    builder = WindowBuilder(WindowSpec(step_seconds=args.step, steps=args.steps))
    train = sample_windows(builder, TRAIN_MONTHS, args.per_flight)
    train = train.take(np.random.default_rng(0).permutation(len(train))[: args.windows])
    normaliser = Normaliser.fit(train)
    print(f"{len(train):,} training windows", flush=True)

    fitted, members, how = chosen(args.detector, args.epochs)
    for detector in fitted:
        detector.fit(train, normaliser)
        print(f"fitted: {detector.name}", flush=True)
    scales = fitted[-1].scales if len(fitted) > 1 else [1.0]
    described, arrays = description_of(members, scales)

    calibration = sample_windows(
        builder, TRAIN_MONTHS, args.calibration_per_flight, calibration=True
    )
    arrays |= {
        "normaliser_mean": normaliser.mean,
        "normaliser_scale": normaliser.scale,
        "calibration_levels": LEVELS,
        "calibration_errors": np.zeros(len(LEVELS)),
    }
    description = {
        "version": f"{datetime.now(UTC):%Y-%m-%d}-{args.step}x{args.steps}",
        "algorithm": args.detector,
        "data_from": "2022-01-01T00:00:00+00:00",
        "data_to": "2022-12-31T23:59:59+00:00",
        "windows": len(train),
        "spec": vars(builder.spec),
        "clip": normaliser.clip,
        "combine": how,
        "members": described,
        "metrics": metrics_of(args.report, args.detector),
        "sha256": "",
    }
    model = AnomalyModel.load(Artifact(description, arrays))

    errors = np.concatenate(
        [
            model.parts(calibration.take(slice(start, start + 50_000)))[0]
            for start in range(0, len(calibration), 50_000)
        ]
    )
    arrays["calibration_errors"] = np.quantile(errors, LEVELS / 100)
    print(f"calibrated on {len(errors):,} windows never used for the training", flush=True)

    # The application must give the same errors as the training code.
    sample = calibration.take(slice(0, 20_000))
    expected = fitted[-1].error(sample)
    obtained = model.parts(sample)[0]
    gap = float(np.max(np.abs(obtained - expected) / np.maximum(np.abs(expected), 1e-3)))
    print(f"largest relative gap between numpy and PyTorch: {gap:.2e}")
    if gap > 1e-2:
        raise SystemExit("the numpy model does not match the trained one: nothing was written")

    description.pop("sha256")
    artifact = ArtifactStore(TRAINED).write(AnomalyModel.NAME, description, arrays)
    size = (TRAINED / f"{AnomalyModel.NAME}.npz").stat().st_size / 1e6
    print(f"written: {TRAINED} ({size:.2f} MB, sha256 {artifact.checksum[:12]})")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--detector", required=True)
    parser.add_argument("--step", type=int, default=10)
    parser.add_argument("--steps", type=int, default=30)
    parser.add_argument("--per-flight", type=int, default=6)
    # More windows per flight than in training: the threshold plays on the rarest one in 1 000.
    parser.add_argument("--calibration-per-flight", type=int, default=30)
    parser.add_argument("--windows", type=int, default=1_500_000)
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--clip", type=float, default=Normaliser.CLIP)
    parser.add_argument("--report", type=Path, default=None, help="report of lab.py")
    args = parser.parse_args()
    if args.report is None:
        args.report = ROOT / "data" / "ai" / "reports" / f"lab-{args.step}x{args.steps}.json"
    return args


if __name__ == "__main__":
    main(parse_arguments())
