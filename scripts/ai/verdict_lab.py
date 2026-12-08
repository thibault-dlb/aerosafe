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
"""Train, measure and export the classifier that tells a measurement error from a manoeuvre.

It learns from labelled cases made out of real flights (see faults.py): the airliners of every
month of the history but August, reported every 1, 5 or 30 s as the three sources do, and the
slow aircraft of the collected traffic. It is measured on August and on slow aircraft it never
saw. It needs the sample of flights at one point per second (`extract_flights.py --sample 20`)
and the archived traffic (`extract_flights.py --live`).

    uv run scripts/ai/verdict_lab.py
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import torch
from dataset import FINE, ROOT, Track, contradicted, flights_of, live_flights, thinned
from detectors import DEVICE, mlp
from faults import Faults, Manoeuvres, is_slow, part
from scenarios import rules_fire
from sklearn.ensemble import HistGradientBoostingClassifier
from torch import nn

from services.anomaly.artifacts import Artifact, ArtifactStore
from services.anomaly.evidence import EVIDENCE_NAMES, EvidenceExtractor
from services.anomaly.features import TrackCleaner
from services.anomaly.verdict import VerdictModel

TRAIN_MONTHS = [1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12]
REPORT_STEPS = [(1, 0.35), (5, 0.45), (30, 0.2)]  # seconds between reports, share of the cases
LIVE_STEPS = [(5, 0.85), (30, 0.15)]  # the collected traffic has one report every 5 s or so
ERROR_ABOVE, REAL_BELOW = 0.8, 0.2
TRAINED = ROOT / "src" / "api" / "services" / "anomaly" / "trained"


def ordinary(track: Track) -> bool:
    """An airliner with the data the cases need."""
    return (
        len(track.times) > 600
        and np.isfinite(track.speed).mean() > 0.98
        and np.nanmedian(track.speed) > 100
        and np.isfinite(track.latitude).all()
    )


def ordinary_slow(track: Track) -> bool:
    """A slow aircraft whose collected reports agree with its positions."""
    return (
        len(track.times) > 80
        and np.isfinite(track.speed).mean() > 0.9
        and np.isfinite(track.heading).mean() > 0.9
        and is_slow(track)
        and np.nanmedian(track.speed) > 20
        and np.isfinite(track.latitude).mean() > 0.4
        and contradicted(track).mean() < 0.02
    )


def one_per(track: Track, step: int) -> Track:
    """The first report of each period of `step` seconds: collected reports come at any second."""
    first = np.unique(track.times // step, return_index=True)[1]
    return part(track, first)


def make_case(
    track: Track, rng: np.random.Generator, cleaner: TrackCleaner, live: bool
) -> tuple[Track, float, bool, int, bool, str] | None:
    """One labelled case: the changed trajectory, the instant to judge, whether it is an error,
    the period of the reports, whether the reports after it are known and what was added."""
    first, last = track.times[0] + 100, track.times[-1] - 150
    if last <= first:
        return None
    start = rng.uniform(first, last)
    periods = LIVE_STEPS if live else REPORT_STEPS
    step = int(rng.choice([s for s, _ in periods], p=[p for _, p in periods]))
    local = part(track, (track.times > start - 320) & (track.times < start + 250))
    base = cleaner.clean(one_per(local, step) if live else thinned(local, step))[0]
    if live:
        base = part(base, np.isfinite(base.speed) & np.isfinite(base.heading))
    if len(base.times) < 8 or np.isnan(base.speed).any() or np.isnan(base.heading).any():
        return None
    is_error = bool(rng.random() < 0.5)
    changed, duration, family = (Faults if is_error else Manoeuvres).apply(base, start, rng)
    # Either while it happens (nothing after yet) or once it is over.
    after = bool(rng.random() < 0.6)
    at = start + rng.uniform(5, max(min(duration, 40), 6) + step)
    if not after:
        changed = part(changed, changed.times <= at)
        if len(changed.times) < 3:
            return None
        at = changed.times[-1]
    return changed, float(at), is_error, step, after, family


class Cases:
    """Clues and what is known of each case."""

    def __init__(self) -> None:
        self.rows, self.labels, self.steps, self.finished, self.families = [], [], [], [], []
        self.extractor, self.cleaner = EvidenceExtractor(), TrackCleaner()

    def add(self, flights: list[Track], wanted: int, rng, live: bool) -> int:
        made, attempts = 0, 0
        while made < wanted and attempts < wanted * 3:
            attempts += 1
            case = make_case(flights[rng.integers(len(flights))], rng, self.cleaner, live)
            if case is None:
                continue
            changed, at, is_error, step, after, family = case
            evidence = self.extractor.extract(changed, at)
            if evidence is None:
                continue
            self.rows.append(evidence.values)
            self.labels.append(int(is_error))
            self.steps.append(step)
            self.finished.append(after)
            self.families.append(family)
            made += 1
        return made

    def arrays(self) -> tuple[np.ndarray, ...]:
        return (
            np.stack(self.rows),
            np.array(self.labels),
            np.array(self.steps),
            np.array(self.finished),
            np.array(self.families),
        )


def airliner_cases(months: list[int], count: int, rng: np.random.Generator) -> Cases:
    made = Cases()
    per_month = count // len(months) + 1
    for month in months:
        flights = [track for _, track in flights_of(month, directory=FINE) if ordinary(track)]
        number = made.add(flights, per_month, rng, live=False)
        print(f"  month {month:02d}: {number} cases from {len(flights)} flights", flush=True)
    return made


def slow_cases(share: str, count: int, rng: np.random.Generator) -> Cases:
    made = Cases()
    flights = [track for _, track in live_flights(share) if ordinary_slow(track)]
    number = made.add(flights, count, rng, live=True)
    print(f"  slow aircraft ({share}): {number} cases from {len(flights)} flights", flush=True)
    return made


class Network:
    def fit(self, rows: np.ndarray, labels: np.ndarray) -> None:
        torch.manual_seed(0)
        self.mean = rows.mean(axis=0)
        self.scale = np.maximum(rows.std(axis=0), 1e-3)
        table = torch.from_numpy(self._scaled(rows)).to(DEVICE)
        target = torch.from_numpy(labels.astype(np.float32)).to(DEVICE)
        self.network = mlp([rows.shape[1], 128, 64, 32, 1]).to(DEVICE)
        optimiser = torch.optim.AdamW(self.network.parameters(), lr=2e-3, weight_decay=1e-3)
        batch, epochs = 1024, 60
        schedule = torch.optim.lr_scheduler.OneCycleLR(
            optimiser, max_lr=4e-3, total_steps=epochs * (len(table) // batch)
        )
        loss = nn.BCEWithLogitsLoss()
        for _ in range(epochs):
            order = torch.randperm(len(table), device=DEVICE)
            for begin in range(0, len(table) - batch + 1, batch):
                chosen = order[begin : begin + batch]
                value = loss(self.network(table[chosen])[:, 0], target[chosen])
                optimiser.zero_grad(set_to_none=True)
                value.backward()
                optimiser.step()
                schedule.step()
        self.network.eval()

    def _scaled(self, rows: np.ndarray) -> np.ndarray:
        return np.clip((rows - self.mean) / self.scale, -8, 8).astype(np.float32)

    @torch.no_grad()
    def probability(self, rows: np.ndarray) -> np.ndarray:
        table = torch.from_numpy(self._scaled(rows)).to(DEVICE)
        return torch.sigmoid(self.network(table)[:, 0]).cpu().numpy()

    def arrays(self) -> dict[str, np.ndarray]:
        stored = {"mean": self.mean, "scale": self.scale}
        layers = [layer for layer in self.network if isinstance(layer, nn.Linear)]
        for index, layer in enumerate(layers):
            stored[f"weight_{index}"] = layer.weight.detach().cpu().numpy()
            stored[f"bias_{index}"] = layer.bias.detach().cpu().numpy()
        return stored


def scores(probability: np.ndarray, labels: np.ndarray) -> dict:
    said_error = probability >= ERROR_ABOVE
    said_real = probability <= REAL_BELOW
    decided = said_error | said_real

    def share(values: np.ndarray) -> float:
        return round(float(values.mean()), 3) if len(values) else 0.0

    return {
        "accuracy": share((probability >= 0.5) == labels),
        "decided": share(decided),
        "accuracy_when_decided": share(said_error[decided] == labels[decided]),
        "real_called_error": share(said_error[labels == 0]),
        "error_called_real": share(said_real[labels == 1]),
    }


def real_triggers(model: VerdictModel, month: int, directory, limit: int) -> dict:
    """What the classifier says of the real triggers of rules R3 to R5 of the test month."""
    found: dict[str, list[str]] = {name: [] for name in ("R3", "R4", "R5")}
    for _, track in flights_of(month, directory=directory):
        if sum(len(values) for values in found.values()) >= limit:
            break
        ends = np.arange(track.times[0] + 120, track.times[-1] - 60, 10)
        if not len(ends):
            continue
        for name, fired in rules_fire(track, ends).items():
            for at in ends[fired & ~np.append(False, fired[:-1])][:3]:
                judgement = model.judge(track, at)
                if judgement is not None:
                    found[name].append(judgement.code)
    return {
        name: {
            "triggers": len(values),
            "measurement_error": round(values.count("ERROR") / max(len(values), 1), 3),
            "real": round(values.count("REAL") / max(len(values), 1), 3),
        }
        for name, values in found.items()
    }


def main(args: argparse.Namespace) -> None:
    print("training cases", flush=True)
    airliners = airliner_cases(args.train_months, args.cases, np.random.default_rng(0)).arrays()
    slow = slow_cases("training", args.cases // 3, np.random.default_rng(1)).arrays()
    rows = np.concatenate([airliners[0], slow[0]])
    labels = np.concatenate([airliners[1], slow[1]])
    print("test cases", flush=True)
    test, truth, steps, finished, families = airliner_cases(
        [args.test_month], args.cases // 8, np.random.default_rng(7)
    ).arrays()
    slow_test = slow_cases("test", args.cases // 16, np.random.default_rng(11)).arrays()

    network = Network()
    network.fit(rows, labels)
    boosting = HistGradientBoostingClassifier(max_iter=400, learning_rate=0.08).fit(rows, labels)

    probability = network.probability(test)
    slow_probability = network.probability(slow_test[0])
    every = np.concatenate([probability, slow_probability])
    every_family = np.concatenate([families, slow_test[4]])
    rejected = [i for i, n in enumerate(EVIDENCE_NAMES) if n.endswith("_rejected")]
    physics = (test[:, rejected].sum(axis=1) > 0).astype(float)
    metrics = {
        "test_data": "errors and manoeuvres added to flights of August 2022",
        "test_cases": len(test),
        "physics_only_accuracy": round(float((physics == truth).mean()), 3),
        "gradient_boosting_accuracy": scores(boosting.predict_proba(test)[:, 1], truth)["accuracy"],
        **scores(probability, truth),
        "slow_aircraft": {"test_cases": len(slow_probability)}
        | scores(slow_probability, slow_test[1]),
        # Of each kind of case, the share called right and the share called the opposite.
        "by_kind": {
            str(kind): {
                "right": round(
                    float(
                        np.mean(
                            every[every_family == kind] <= REAL_BELOW
                            if kind == "manoeuvre"
                            else every[every_family == kind] >= ERROR_ABOVE
                        )
                    ),
                    3,
                ),
                "opposite": round(
                    float(
                        np.mean(
                            every[every_family == kind] >= ERROR_ABOVE
                            if kind == "manoeuvre"
                            else every[every_family == kind] <= REAL_BELOW
                        )
                    ),
                    3,
                ),
            }
            for kind in np.unique(every_family)
        },
        "by_case": {
            f"{step}s_{'afterwards' if after else 'while_it_happens'}": scores(
                probability[(steps == step) & (finished == after)],
                truth[(steps == step) & (finished == after)],
            )
            for step, _ in REPORT_STEPS
            for after in (True, False)
        },
    }

    description = {
        "version": f"{datetime.now(UTC):%Y-%m-%d}",
        "clues": list(EVIDENCE_NAMES),
        "error_above": ERROR_ABOVE,
        "real_below": REAL_BELOW,
        "training_cases": len(rows),
        "metrics": metrics,
    }
    arrays = network.arrays()
    model = VerdictModel.load(Artifact(description, arrays))
    gap = float(np.abs(model.probability(test) - probability).max())
    print(f"largest gap between numpy and PyTorch: {gap:.2e}")
    if gap > 1e-3:
        raise SystemExit("the numpy model does not match the trained one: nothing was written")

    metrics["real_triggers_every_second"] = real_triggers(
        model, args.test_month, FINE, args.triggers
    )
    metrics["real_triggers_every_5s"] = real_triggers(
        model, args.test_month, ROOT / "data" / "ai" / "tracks", args.triggers
    )
    for key, value in metrics.items():
        print(key, value)

    output = ROOT / "data" / "ai" / "reports"
    output.mkdir(parents=True, exist_ok=True)
    (output / "verdict.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    ArtifactStore(args.output).write(VerdictModel.NAME, description, arrays)
    print(f"written: {args.output}")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--train-months", type=int, nargs="+", default=TRAIN_MONTHS)
    parser.add_argument("--test-month", type=int, default=8)
    parser.add_argument("--cases", type=int, default=400_000)
    parser.add_argument("--triggers", type=int, default=4000)
    parser.add_argument("--output", type=Path, default=TRAINED, help="where the model is written")
    return parser.parse_args()


if __name__ == "__main__":
    main(parse_arguments())
