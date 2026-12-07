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
"""Compare the candidate detectors with each other and with rules R3 to R5.

Training and calibration use every month but August; the detector is chosen on August.

    uv run scripts/ai/lab.py                    # every detector, windows of 5 minutes
    uv run scripts/ai/lab.py --steps 12         # windows of 2 minutes
    uv run scripts/ai/lab.py --only "robust z-score" --confirm 2 4 6 9 10 12

Choosing on August flatters the figures of the winner. `--confirm` measures again on the flights of
other months kept aside from the training (they only calibrate the scores): those played no part
in the choice.

Two measures decide:
- detection: share of the injected anomalies seen while they last;
- false alarms: episodes raised per hour of untouched flight, evaluated every 30 s.
Each detector gets the threshold that gives it the same false alarm rate as rules R3 to R5.
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
from dataset import (
    ROOT,
    Track,
    WindowBuilder,
    Windows,
    flights_of,
    is_calibration,
    plausible,
    sample_windows,
    thinned,
)
from detectors import Ensemble, Neural, RobustZ
from scenarios import SCENARIOS, rules_fire

from services.anomaly.features import Normaliser, WindowSpec

TRAIN_MONTHS = [1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12]
TEST_MONTH = 8
EVALUATION_PERIOD = 30  # seconds between two evaluations, as in a replay
STEPS = 30  # steps of a window, set from the arguments


def candidates(epochs: int) -> list:
    """Single detectors first: the ensembles reuse them once they are fitted.

    A first round also measured an isolation forest, a PCA and larger autoencoders: the small
    autoencoders and the forecasters did best, and see different things.
    """
    robust = RobustZ()
    tiny = Neural(latent=2, epochs=epochs)
    small = Neural(latent=3, epochs=epochs)
    four = Neural(latent=4, epochs=epochs)
    forecast = Neural(horizon=6, epochs=epochs)
    longer = Neural(horizon=12, epochs=epochs)
    longest = Neural(horizon=18, epochs=epochs) if STEPS > 18 else Neural(horizon=9, epochs=epochs)
    peaks = Neural(horizon=12, top=3, epochs=epochs)
    sure_short = Neural(horizon=6, epochs=epochs, probabilistic=True)
    sure = Neural(horizon=12, epochs=epochs, probabilistic=True)
    sure_peaks = Neural(horizon=12, top=3, epochs=epochs, probabilistic=True)
    sure_all = Neural(latent=4, epochs=epochs, probabilistic=True)
    return [
        robust,
        tiny,
        small,
        four,
        forecast,
        longer,
        longest,
        peaks,
        sure_short,
        sure,
        sure_peaks,
        sure_all,
        Ensemble([sure, robust], "mean"),
        Ensemble([sure_short, sure, robust], "mean"),
        Ensemble([tiny, sure, robust], "mean"),
        Ensemble([tiny, longer, sure, robust], "mean"),
        Ensemble([tiny, forecast, sure_short, sure, robust], "mean"),
        Ensemble([longer, robust], "mean"),
        Ensemble([four, longer, robust], "mean"),
        Ensemble([small, longer, robust], "mean"),
        Ensemble([four, forecast, longer, robust], "mean"),
        Ensemble([four, forecast, robust], "mean"),
        Ensemble([four, longer, robust], "max"),
        Ensemble([tiny, forecast, longer, robust], "mean"),
        # The forecasters see sudden changes, the autoencoder odd shapes that last.
        Ensemble([sure_short, sure], "mean"),
        Ensemble([sure_short, sure_all], "mean"),
        Ensemble([sure, sure_all], "mean"),
        Ensemble([sure_short, sure, sure_all], "mean"),
        Ensemble([sure_short, sure, sure_all, robust], "mean"),
        Ensemble([sure_short, sure, sure_all], "max"),
        Ensemble([sure, sure_all], "max"),
    ]


def selected(detectors: list, names: list[str] | None) -> list:
    """The detectors asked for, each ensemble after its members."""
    if not names:
        return detectors
    unknown = set(names) - {detector.name for detector in detectors}
    if unknown:
        raise SystemExit(f"unknown detectors: {sorted(unknown)}")
    wanted: list = []
    for detector in detectors:
        if detector.name in names:
            wanted += [
                part for part in [*getattr(detector, "members", []), detector] if part not in wanted
            ]
    return wanted


class TestBench:
    """The flights the detectors are measured on, the same for every one of them: those of the
    months given, or only the ones kept aside from the training."""

    def __init__(
        self,
        builder: WindowBuilder,
        months: list[int],
        clean: int,
        injected: int,
        report_step: int = 5,
        seed: int = 1,
        kept_aside: bool = False,
    ) -> None:
        self.builder = builder
        rng = np.random.default_rng(seed)
        duration = builder.spec.duration_seconds
        longest = max(scenario.duration for scenario in SCENARIOS)
        # `thinned` copies: a few flights of a month do not keep the whole month in memory.
        usable = [
            track if report_step == 5 and not kept_aside else thinned(track, report_step)
            for month in months
            for flight_id, track in flights_of(month)
            if (not kept_aside or is_calibration(flight_id))
            and track.times[-1] - track.times[0] > duration + longest + 120
        ]
        rng.shuffle(usable)
        usable = usable[: clean + 12_000]  # plenty for the cases, and lighter on memory
        # The rules read the reports as they come: their rate on them says what the glitches cost.
        self.raw = usable[:clean]
        usable = [builder.cleaner.clean(track)[0] for track in usable]
        self.clean = [self._clean_flight(track) for track in usable[:clean]]
        self.hours = sum(len(ends) for _, ends, _ in self.clean) * EVALUATION_PERIOD / 3600
        self.injected = {s.name: self._inject(s, usable[clean:], injected, rng) for s in SCENARIOS}

    def _clean_flight(self, track: Track):
        ends = np.arange(track.times[0] + self.builder.spec.duration_seconds, track.times[-1], 30)
        windows = self.builder.build(track, ends)
        ends = ends[windows.valid]
        return track, ends, windows.take(windows.valid)

    def _inject(self, scenario, tracks, wanted: int, rng) -> list:
        """Cases of one anomaly: the modified track and the instants at which it is looked at."""
        cases = []
        duration = self.builder.spec.duration_seconds
        for index in rng.permutation(len(tracks)):
            track = tracks[index]
            first = track.times[0] + duration
            last = track.times[-1] - scenario.duration - 30
            if last <= first:
                continue
            start = rng.uniform(first, last)
            changed = scenario.apply(track, track.times - start)
            ends = track.times[
                (track.times > start) & (track.times <= start + scenario.duration + 30)
            ]
            ends = ends[:: max(1, len(ends) // 12)]
            if not len(ends):
                continue
            windows = self.builder.build(changed, ends)
            if not windows.valid.all():
                continue
            # The flight must be ordinary before the anomaly starts, or it measures nothing.
            before = self.builder.build(track, np.array([ends[-1]]))
            if not (before.valid.all() and plausible(before).all()):
                continue
            cases.append((changed, ends, windows))
            if len(cases) == wanted:
                break
        return cases

    def rules(self) -> dict:
        alarms, per_rule = 0, {"R3": 0, "R4": 0, "R5": 0}
        for track, ends, _ in self.clean:
            fired = rules_fire(track, ends)
            for name, values in fired.items():
                episodes = int(np.sum(values & ~np.append(False, values[:-1])))
                per_rule[name] += episodes
                alarms += episodes
        detection = {}
        for name, cases in self.injected.items():
            seen = sum(
                any(values.any() for values in rules_fire(track, ends).values())
                for track, ends, _ in cases
            )
            detection[name] = seen / len(cases)
        raw = 0
        for track, (_, ends, _) in zip(self.raw, self.clean, strict=True):
            for values in rules_fire(track, ends).values():
                raw += int(np.sum(values & ~np.append(False, values[:-1])))
        return {
            "false_alarms_per_hour_raw": raw / self.hours,
            "false_alarms_per_hour": alarms / self.hours,
            "per_rule_per_hour": {k: v / self.hours for k, v in per_rule.items()},
            "detection": detection,
        }

    def errors(self, detector) -> tuple[list[np.ndarray], dict[str, list[np.ndarray]]]:
        """The errors of every window of the bench, computed in one batch per group."""

        def batched(parts: list[Windows]) -> list[np.ndarray]:
            errors = detector.error(Windows.concatenate(parts))
            return np.split(errors, np.cumsum([len(part) for part in parts])[:-1])

        clean = batched([windows for _, _, windows in self.clean])
        injected = {n: batched([w for _, _, w in cases]) for n, cases in self.injected.items()}
        return clean, injected

    def measure(
        self, errors: tuple[list[np.ndarray], dict[str, list[np.ndarray]]], budget: float
    ) -> dict:
        """Detection at the threshold that raises `budget` episodes per hour."""
        clean, injected = errors

        def rate(threshold: float) -> float:
            episodes = 0
            for values in clean:
                above = values > threshold
                episodes += int(np.sum(above & ~np.append(False, above[:-1])))
            return episodes / self.hours

        every = np.concatenate(clean)
        low, high = 0.5, 1.0
        for _ in range(30):
            middle = (low + high) / 2
            low, high = (
                (middle, high) if rate(np.quantile(every, middle)) > budget else (low, middle)
            )
        threshold = float(np.quantile(every, high))
        detection = {
            name: sum(bool((values > threshold).any()) for values in cases) / len(cases)
            for name, cases in injected.items()
        }
        return {
            "threshold": threshold,
            "quantile": high,
            "false_alarms_per_hour": rate(threshold),
            "detection": detection,
        }


def main(args: argparse.Namespace) -> None:
    global STEPS
    STEPS = args.steps
    Normaliser.CLIP = args.clip
    builder = WindowBuilder(WindowSpec(step_seconds=args.step, steps=args.steps))
    rng = np.random.default_rng(0)
    started = time.monotonic()
    print("training windows", flush=True)
    train = sample_windows(builder, args.train_months, args.per_flight)
    train = train.take(rng.permutation(len(train))[: args.windows])
    normaliser = Normaliser.fit(train)
    print(f"{len(train):,} training windows ({time.monotonic() - started:.0f} s)", flush=True)

    months = args.confirm or [args.test_month]

    def bench_of(report_step: int) -> TestBench:
        return TestBench(
            builder,
            months,
            args.clean,
            args.injected,
            report_step=report_step,
            kept_aside=bool(args.confirm),
        )

    bench = bench_of(args.report_step)
    rules = bench.rules()
    budget = rules["false_alarms_per_hour"]
    print(
        f"rules R3-R5: {budget:.3f} episodes per flight hour on cleaned flights, "
        f"{rules['false_alarms_per_hour_raw']:.3f} on raw reports {rules['per_rule_per_hour']}"
    )

    report = {
        "test_data": (
            f"flights of months {months} of 2022 used neither to train nor to choose"
            if args.confirm
            else "August 2022, never used for the training"
        ),
        "spec": vars(builder.spec),
        "clip": args.clip,
        "windows": len(train),
        "rules": rules,
        "detectors": {},
    }
    # The same detectors, fitted once, also read data reported every 30 s, as OpenSky sends it.
    slow = bench_of(30)
    slow_rules = slow.rules()
    report["rules_30s"] = slow_rules
    for detector in selected(candidates(args.epochs), args.only):
        began = time.monotonic()
        detector.fit(train, normaliser)
        errors = bench.errors(detector)
        results = bench.measure(errors, budget)
        strict = bench.measure(errors, budget / 4)
        results["detection_strict"] = strict["detection"]
        at_30s = slow.measure(slow.errors(detector), budget)
        results["detection_30s"] = at_30s["detection"]
        report["detectors"][detector.name] = results
        mean = np.mean(list(results["detection"].values()))
        mean_strict = np.mean(list(strict["detection"].values()))
        mean_slow = np.mean(list(at_30s["detection"].values()))
        print(
            f"{detector.name:48s} mean detection {mean:6.1%} (strict {mean_strict:6.1%}, "
            f"30 s {mean_slow:6.1%}) in {time.monotonic() - began:.0f} s",
            flush=True,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")

    names = list(report["detectors"])
    print("\n" + f"{'anomaly':34s}{'rules':>7s}" + "".join(f"{n[:13]:>15s}" for n in names))
    for scenario in SCENARIOS:
        line = f"{scenario.name:34s}{rules['detection'][scenario.name]:7.0%}"
        line += "".join(
            f"{report['detectors'][n]['detection'][scenario.name]:15.0%}" for n in names
        )
        print(line)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nreport: {args.output} ({time.monotonic() - started:.0f} s)")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--step", type=int, default=10)
    parser.add_argument("--steps", type=int, default=30)
    parser.add_argument("--per-flight", type=int, default=8)
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--clip", type=float, default=Normaliser.CLIP)
    parser.add_argument("--report-step", type=int, default=5, help="period of the test reports")
    parser.add_argument("--train-months", type=int, nargs="+", default=TRAIN_MONTHS)
    parser.add_argument("--test-month", type=int, default=TEST_MONTH)
    parser.add_argument("--windows", type=int, default=2_000_000)
    parser.add_argument("--clean", type=int, default=2000, help="untouched flights of August")
    parser.add_argument("--injected", type=int, default=500, help="cases per anomaly")
    parser.add_argument("--only", nargs="+", help="names of the detectors to measure")
    parser.add_argument("--confirm", type=int, nargs="+", help="months of flights kept aside")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    if args.output is None:
        suffix = "" if args.clip == Normaliser.CLIP else f"-clip{args.clip:g}"
        suffix += "-confirm" if args.confirm else "-only" if args.only else ""
        name = f"lab-{args.step}x{args.steps}{suffix}.json"
        args.output = ROOT / "data" / "ai" / "reports" / name
    return args


if __name__ == "__main__":
    main(parse_arguments())
