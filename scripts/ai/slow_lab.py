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
"""Train, measure and export the model of the slow aircraft.

The history only holds airliners, whose model finds the ordinary flying of a light aircraft or of
a helicopter very unusual. This one learns from the slow aircraft of the collected traffic
(`extract_flights.py --live`), on the reports their positions confirm. The aircraft are shared
out between training, calibration and test. The candidates are compared on the calibration
aircraft; the figures stored with the model are those of the test aircraft. As for the airliners,
the model and rules R3 to R5 are compared at the same rate of false alarms.

    uv run scripts/ai/slow_lab.py
"""

import argparse
import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from dataset import LIVE, ROOT, Track, contradicted, live_flights
from detectors import Ensemble, Neural, RobustZ
from export_model import LEVELS, TRAINED, described, description_of
from scenarios import SCENARIOS, rules_fire

from services.anomaly.artifacts import Artifact, ArtifactStore
from services.anomaly.features import Normaliser, WindowBuilder, Windows, WindowSpec
from services.anomaly.model import AnomalyModel

# The heading of a helicopter or of a light aircraft stays meaningful at low speed.
SPEC = WindowSpec(min_turn_speed=20.0)
# Seconds between two windows: closer in training, to learn from every part of a short flight.
TRAINING_STRIDE, EVALUATION_STRIDE = 10, 30


class Flights:
    """The flights of one share, and their windows within the reach of this model."""

    def __init__(self, share: str, stride: int) -> None:
        self.builder = WindowBuilder(SPEC)
        router = WindowBuilder(WindowSpec())
        self.tracks: list[Track] = []
        self.ends: list[np.ndarray] = []
        self.windows: list[Windows] = []
        self.confirmed: list[np.ndarray] = []  # windows whose reports agree with the positions
        for _, track in live_flights(share):
            if len(track.times) < 40 or np.nanmin(track.speed, initial=np.inf) >= 90:
                continue
            ends = np.arange(track.times[0] + SPEC.duration_seconds, track.times[-1] + 1, stride)
            if not len(ends):
                continue
            routing = router.build(track, ends)
            slow = routing.valid & ~AnomalyModel.fast(routing, router.spec.step_seconds)
            if not slow.any():
                continue
            ends = ends[slow]
            windows = self.builder.build(track, ends)
            keep = windows.valid & possible(windows)
            if not keep.any():
                continue
            ends, windows = ends[keep], windows.take(keep)
            wrong = track.times[contradicted(track)]
            before = np.searchsorted(wrong, ends - SPEC.duration_seconds, side="left")
            self.tracks.append(track)
            self.ends.append(ends)
            self.windows.append(windows)
            self.confirmed.append(before == np.searchsorted(wrong, ends, side="right"))

    def all(self, confirmed_only: bool) -> Windows:
        return Windows.concatenate(
            [
                windows.take(confirmed) if confirmed_only else windows
                for windows, confirmed in zip(self.windows, self.confirmed, strict=True)
            ]
        )


def possible(windows: Windows) -> np.ndarray:
    """Windows without a value no light aircraft or helicopter can produce."""
    rates = np.abs(windows.rates)
    altitude, speed = windows.context[:, 0], windows.context[:, 1]
    return (
        (rates[:, 0].max(axis=1) < 60)
        & (rates[:, 1].max(axis=1) < 8)
        & (rates[:, 2].max(axis=1) < 20)
        & (altitude > -500)
        & (altitude < 16_000)
        & (speed >= 0)
        & (speed < 250)
    )


# Sizes of the hidden layers, and the horizons of the two forecasters of an ensemble.
SIZES = {"small": (96, 48), "medium": (192, 96)}
HORIZONS = ((6, 12), (3, 6))


def weighing_short(member: Neural, top: int, sample: Windows) -> Neural:
    """The same network, judged on its `top` worst steps only: a short anomaly weighs more."""
    variant = copy.copy(member)
    variant.top, variant.name = top, f"{member.name} top{top}"
    variant.channel_scale = member.channel_scale.new_tensor(1.0)
    variant.channel_scale = member.channel_scale.new_tensor(
        np.quantile(variant.channel_error(sample), 0.99, axis=0)
    ).clamp_min(1e-4)
    return variant


def candidates(train: Windows, normaliser: Normaliser, epochs: int) -> dict[str, Ensemble]:
    """Every combination of the networks trained here, each network being trained once."""
    sample = train.take(slice(0, 200_000))
    statistics = RobustZ()
    statistics.fit(sample, normaliser)
    found = {}
    for size, hidden in SIZES.items():
        forecasters = {
            horizon: Neural(hidden, horizon=horizon, probabilistic=True, epochs=epochs, batch=1024)
            for horizon in (3, 6, 12)
        }
        autoencoder = Neural(hidden, latent=4, probabilistic=True, epochs=epochs, batch=1024)
        for member in [*forecasters.values(), autoencoder]:
            member.fit(train, normaliser)
        for horizons in HORIZONS:
            whole = [*(forecasters[horizon] for horizon in horizons), autoencoder]
            for top in (0, 3):
                networks = [weighing_short(m, top, sample) for m in whole] if top else whole
                for extra in (False, True):
                    for how in ("mean", "max"):
                        members = [*networks, statistics] if extra else list(networks)
                        ensemble = Ensemble(members, how)
                        ensemble.fit(train, normaliser)
                        found[f"{size}: {ensemble.name}"] = ensemble
    return found


def episodes(above: np.ndarray) -> int:
    return int(np.sum(above & ~np.append(False, above[:-1])))


def split(values: np.ndarray, sizes: list[int]) -> list[np.ndarray]:
    return np.split(values, np.cumsum(sizes)[:-1])


class Bench:
    """Untouched flights, and the same anomalies as for the airliners added to slow ones."""

    def __init__(self, flights: Flights, injected: int, seed: int = 1) -> None:
        self.flights = flights
        rng = np.random.default_rng(seed)
        self.hours = sum(len(ends) for ends in flights.ends) * EVALUATION_STRIDE / 3600
        self.confirmed_hours = sum(c.sum() for c in flights.confirmed) * EVALUATION_STRIDE / 3600
        self.untouched = flights.all(confirmed_only=False)
        self.injected = {s.name: self._inject(s, injected, rng) for s in SCENARIOS}

    def _inject(self, scenario, wanted: int, rng) -> list:
        cases = []
        builder = self.flights.builder
        order = rng.permutation(len(self.flights.tracks))
        for index in np.tile(order, 3):
            track, ends = self.flights.tracks[index], self.flights.ends[index]
            confirmed = ends[self.flights.confirmed[index]]
            # The anomaly starts after a window whose reports are all confirmed.
            confirmed = confirmed[confirmed <= track.times[-1] - scenario.duration - 30]
            if not len(confirmed):
                continue
            start = float(rng.choice(confirmed))
            changed = scenario.apply(track, track.times - start)
            seen = track.times[
                (track.times > start) & (track.times <= start + scenario.duration + 30)
            ]
            seen = seen[:: max(1, len(seen) // 12)]
            if not len(seen):
                continue
            windows = builder.build(changed, seen)
            if windows.valid.all():
                cases.append((changed, seen, windows))
            if len(cases) == wanted:
                break
        return cases

    def rules(self) -> dict:
        alarms = confirmed_alarms = 0
        for track, ends, confirmed in zip(
            self.flights.tracks, self.flights.ends, self.flights.confirmed, strict=True
        ):
            for values in rules_fire(track, ends).values():
                alarms += episodes(values)
                confirmed_alarms += episodes(values[confirmed])
        return {
            "false_alarms_per_hour": confirmed_alarms / self.confirmed_hours,
            "false_alarms_per_hour_all_reports": alarms / self.hours,
            "detection": {
                name: float(
                    np.mean(
                        [
                            any(v.any() for v in rules_fire(track, ends).values())
                            for track, ends, _ in cases
                        ]
                    )
                )
                for name, cases in self.injected.items()
            },
        }

    def errors(self, error) -> "Errors":
        return Errors(self, error)


class Errors:
    """The errors of one model on a bench, read at any threshold."""

    def __init__(self, bench: Bench, error) -> None:
        self.bench = bench
        self.every = error(bench.untouched)
        self.untouched = split(self.every, [len(w) for w in bench.flights.windows])
        self.injected = {
            name: split(
                error(Windows.concatenate([windows for _, _, windows in cases])),
                [len(windows) for _, _, windows in cases],
            )
            for name, cases in bench.injected.items()
        }

    def at(self, threshold: float) -> dict:
        """What the model does when this error raises an alert."""
        flagged = total = alarms = confirmed_alarms = 0
        for values, confirmed in zip(self.untouched, self.bench.flights.confirmed, strict=True):
            above = values > threshold
            alarms += episodes(above)
            confirmed_alarms += episodes(above[confirmed])
            flagged += int(above[confirmed].sum())
            total += int(confirmed.sum())
        return {
            "windows_above": flagged / max(total, 1),
            "false_alarms_per_hour": confirmed_alarms / self.bench.confirmed_hours,
            "false_alarms_per_hour_all_reports": alarms / self.bench.hours,
            "detection": {
                name: float(np.mean([(part > threshold).any() for part in parts]))
                for name, parts in self.injected.items()
            },
        }

    def threshold_for(self, false_alarms_per_hour: float) -> float:
        """The lowest threshold that raises no more false alarms than that."""
        levels = np.quantile(self.every, np.linspace(0.8, 1.0, 4001))
        low, high = 0, len(levels) - 1
        while low < high:
            middle = (low + high) // 2
            rate = sum(
                episodes((values > levels[middle])[confirmed])
                for values, confirmed in zip(
                    self.untouched, self.bench.flights.confirmed, strict=True
                )
            )
            if rate / self.bench.confirmed_hours > false_alarms_per_hour:
                low = middle + 1
            else:
                high = middle
        return float(levels[low])


def mean(values: dict) -> float:
    return round(float(np.mean(list(values.values()))), 3)


def main(args: argparse.Namespace) -> None:
    training = Flights("training", TRAINING_STRIDE)
    train = training.all(confirmed_only=True)
    train = train.take(np.random.default_rng(0).permutation(len(train)))
    normaliser = Normaliser.fit(train)
    print(f"{len(train):,} training windows from {len(training.tracks)} flights", flush=True)

    calibration = Flights("calibration", EVALUATION_STRIDE)
    reference = calibration.all(confirmed_only=True)
    print(f"{len(reference):,} calibration windows", flush=True)
    comparison = Bench(calibration, args.injected)

    # Chosen on the sum of two measures: at the threshold of the application (99.9) and at the
    # rate of false alarms of the rules.
    rate = comparison.rules()["false_alarms_per_hour"]
    results, fitted = {}, candidates(train, normaliser, args.epochs)
    for name, detector in fitted.items():
        errors = comparison.errors(detector.error)
        at_threshold = errors.at(float(np.quantile(detector.error(reference), 0.999)))
        equal = errors.at(errors.threshold_for(rate))
        results[name] = (mean(at_threshold["detection"]), mean(equal["detection"]))
    for name in sorted(results, key=lambda n: -sum(results[n]))[:5]:
        at_threshold, equal = results[name]
        print(f"{at_threshold:6.1%} at 99.9, {equal:6.1%} at equal false alarms  {name}")
    chosen = max(results, key=lambda n: sum(results[n]))
    detector = fitted[chosen]
    print(f"chosen among {len(results)}: {chosen}", flush=True)

    members, arrays = description_of(detector.members, detector.scales)
    arrays |= {
        "normaliser_mean": normaliser.mean,
        "normaliser_scale": normaliser.scale,
        "calibration_levels": LEVELS,
        "calibration_errors": np.zeros(len(LEVELS)),
    }
    days = sorted(path.name[:10] for path in LIVE.glob("*.parquet"))
    description = {
        "version": f"{datetime.now(UTC):%Y-%m-%d}-slow-{SPEC.step_seconds}x{SPEC.steps}",
        "algorithm": f"{detector.name}, slow aircraft",
        "data_from": f"{days[0]}T00:00:00+00:00",
        "data_to": f"{days[-1]}T23:59:59+00:00",
        "windows": len(train),
        "spec": vars(SPEC),
        "clip": normaliser.clip,
        "combine": detector.how,
        "members": members,
        "metrics": {},
        "sha256": "",
    }
    model = AnomalyModel.load(Artifact(description, arrays))

    def errors(windows: Windows) -> np.ndarray:
        return np.concatenate(
            [
                model.parts(windows.take(slice(start, start + 20_000)))[0]
                for start in range(0, len(windows), 20_000)
            ]
        )

    arrays["calibration_errors"] = np.quantile(errors(reference), LEVELS / 100)
    sample = reference.take(slice(0, 20_000))
    expected, obtained = detector.error(sample), model.parts(sample)[0]
    gap = float(np.max(np.abs(obtained - expected) / np.maximum(np.abs(expected), 1e-3)))
    print(f"largest relative gap between numpy and PyTorch: {gap:.2e}")
    if gap > 1e-2:
        raise SystemExit("the numpy model does not match the trained one: nothing was written")

    test = Flights("test", EVALUATION_STRIDE)
    bench = Bench(test, args.injected, seed=2)
    rules = bench.rules()
    errors = bench.errors(detector.error)
    measured = errors.at(float(np.interp(99.9, LEVELS, arrays["calibration_errors"])))
    equal = errors.at(errors.threshold_for(rules["false_alarms_per_hour"]))
    airliners = AnomalyModel.load(ArtifactStore(TRAINED).read(AnomalyModel.NAME))
    built = Windows.concatenate(
        [
            WindowBuilder(airliners.spec).build(track, ends)
            for track, ends in zip(test.tracks, test.ends, strict=True)
        ]
    )
    usual = np.concatenate(test.confirmed) & built.valid
    above = airliners.score(airliners.parts(built.take(usual))[0]) >= 99.9

    metrics = {
        "test_data": "slow aircraft of the collected traffic never used for the training",
        "test_flights": len(test.tracks),
        "test_hours": round(bench.hours, 1),
        "confirmed_share": round(float(np.concatenate(test.confirmed).mean()), 3),
        "windows_above": round(measured["windows_above"], 4),
        "windows_above_with_the_airliner_model": round(float(above.mean()), 4),
        # `false_alarms_per_hour`, `mean_detection` and `detection` compare the model with the
        # rules at the same rate of false alarms; `at_threshold` is the application's setting.
        "false_alarms_per_hour": {
            "model": round(float(equal["false_alarms_per_hour"]), 3),
            "rules_r3_r5": round(float(rules["false_alarms_per_hour"]), 3),
            "rules_r3_r5_all_reports": round(float(rules["false_alarms_per_hour_all_reports"]), 3),
        },
        "mean_detection": {
            "model": mean(equal["detection"]),
            "rules_r3_r5": mean(rules["detection"]),
        },
        "at_threshold": {
            "mean_detection": mean(measured["detection"]),
            "false_alarms_per_hour": round(float(measured["false_alarms_per_hour"]), 3),
            "false_alarms_per_hour_all_reports": round(
                float(measured["false_alarms_per_hour_all_reports"]), 3
            ),
        },
        "detection": [
            described(name)
            | {"model": round(value, 3), "rules_r3_r5": round(rules["detection"][name], 3)}
            for name, value in equal["detection"].items()
        ],
    }
    for key, value in metrics.items():
        if key != "detection":
            print(key, value)
    print(
        ", ".join(
            f"{n.split(',')[0]} {v:.0%}/{rules['detection'][n]:.0%}"
            for n, v in equal["detection"].items()
        )
    )

    description["metrics"] = metrics
    description.pop("sha256")
    artifact = ArtifactStore(args.output).write(AnomalyModel.SLOW_NAME, description, arrays)
    report = ROOT / "data" / "ai" / "reports" / "slow.json"
    report.write_text(json.dumps(metrics | {"candidates": results}, indent=2), encoding="utf-8")
    print(f"written: {args.output} (sha256 {artifact.checksum[:12]})")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--injected", type=int, default=200, help="cases of each anomaly")
    parser.add_argument("--output", type=Path, default=TRAINED)
    return parser.parse_args()


if __name__ == "__main__":
    main(parse_arguments())
