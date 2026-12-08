"""Clues that tell a measurement error from a real manoeuvre, and the network applied to them."""

import numpy as np
import pytest

from services.anomaly.evidence import EARTH_RADIUS_M, EVIDENCE_NAMES, EvidenceExtractor
from services.anomaly.features import Track
from services.anomaly.network import Network


def eastbound(seconds: int = 300, every: int = 5, speed: float = 200.0) -> Track:
    """Level flight to the east at the equator, with positions that match its speed."""
    times = np.arange(0.0, seconds + 1, every)
    longitude = np.degrees(speed * times / EARTH_RADIUS_M)
    return Track(
        times,
        np.full(len(times), 10_000.0),
        np.full(len(times), speed),
        np.full(len(times), 90.0),
        np.zeros(len(times)),
        longitude,
    )


def clue(track: Track, at: float, name: str) -> float:
    evidence = EvidenceExtractor().extract(track, at)
    assert evidence is not None
    return float(evidence.values[EVIDENCE_NAMES.index(name)])


def test_there_is_one_value_per_clue() -> None:
    evidence = EvidenceExtractor().extract(eastbound(), 150.0)

    assert evidence is not None
    assert evidence.values.shape == (len(EVIDENCE_NAMES),)
    assert evidence.seconds_after == 60.0
    assert np.isfinite(evidence.values).all()


def test_a_spike_comes_back_and_is_rejected() -> None:
    track = eastbound()
    track.altitude[30] = 500.0

    assert clue(track, 150.0, "altitude_reversal") >= 1.0
    assert clue(track, 150.0, "altitude_persistence") == 0.0
    assert clue(track, 150.0, "altitude_rejected") == 1.0


def test_a_descent_lasts_and_goes_on() -> None:
    track = eastbound()
    track.altitude[30:] -= 150.0 * np.arange(1, len(track.times) - 29)

    assert clue(track, 160.0, "altitude_reversal") == 0.0
    assert clue(track, 160.0, "altitude_persistence") == 1.0
    assert clue(track, 160.0, "altitude_follow_through") > 0.0
    assert clue(track, 160.0, "altitude_rejected") == 0.0


def test_a_speed_that_disagrees_with_the_movement_shows() -> None:
    track = eastbound()
    consistent = clue(track, 150.0, "speed_gap_at_jump")
    track.speed[28:34] = 320.0

    assert consistent == pytest.approx(0.0, abs=0.05)
    assert clue(track, 150.0, "speed_gap_at_jump") > 1.0


def test_a_heading_that_disagrees_with_the_movement_shows() -> None:
    track = eastbound()
    track.heading[28:34] = 180.0

    assert clue(track, 150.0, "heading_gap_at_jump") > 1.0


def test_a_speed_wrong_all_along_shows_over_positions_far_apart() -> None:
    track = eastbound()
    consistent = [clue(track, 150.0, name) for name in ("long_speed_gap", "long_heading_gap")]
    track.speed[:], track.heading[:] = 320.0, 180.0

    assert consistent == pytest.approx([0.0, 0.0], abs=0.05)
    assert clue(track, 150.0, "long_speed_gap") > 1.0
    assert clue(track, 150.0, "long_heading_gap") > 1.0


@pytest.mark.parametrize(("at", "followed"), [(30.0, 0.1), (150.0, 0.5), (900.0, 1.0)])
def test_how_long_the_flight_has_been_followed_is_a_clue(at: float, followed: float) -> None:
    assert clue(eastbound(seconds=900), at, "followed") == pytest.approx(followed)


def test_values_that_stop_changing_show() -> None:
    track = eastbound()
    track.speed[::2] += 1.0  # real reports are never perfectly steady
    steady = clue(track, 150.0, "frozen")
    track.speed[20:40] = 260.0

    assert steady == 0.0
    assert clue(track, 150.0, "frozen") > 0.4


def test_without_positions_the_clues_say_so() -> None:
    track = eastbound()
    blind = Track(track.times, track.altitude, track.speed, track.heading)

    assert clue(blind, 150.0, "positions_known") == 0.0
    assert clue(track, 150.0, "positions_known") == 1.0


def test_unknown_positions_and_quantities_are_tolerated() -> None:
    track = eastbound()
    track.latitude[:] = np.nan
    track.speed[:] = np.nan

    assert clue(track, 150.0, "positions_known") == 0.0
    assert clue(track, 150.0, "speed_largest_rate") == 0.0


def test_too_few_reports_give_nothing() -> None:
    assert EvidenceExtractor().extract(eastbound(seconds=5), 5.0) is None


def test_the_network_applies_its_layers_with_a_gelu_between_them() -> None:
    network = Network.from_arrays(
        {
            "weight_0": np.array([[1.0, 0.0], [0.0, -1.0]], dtype=np.float32),
            "bias_0": np.zeros(2, dtype=np.float32),
            "weight_1": np.array([[1.0, 1.0]], dtype=np.float32),
            "bias_1": np.array([0.5], dtype=np.float32),
        }
    )

    output = network.forward(np.array([[2.0, 3.0]]))

    expected = Network.gelu(np.array([2.0, -3.0])).sum() + 0.5
    assert (network.inputs, network.outputs) == (2, 1)
    np.testing.assert_allclose(output, [[expected]], rtol=1e-6)
    assert Network.gelu(np.array([0.0]))[0] == 0.0
    assert Network.gelu(np.array([5.0]))[0] == pytest.approx(5.0, abs=1e-4)


def test_a_network_without_layers_is_refused() -> None:
    with pytest.raises(ValueError):
        Network.from_arrays({})


def test_the_sharpest_instant_leaves_the_impossible_values_aside() -> None:
    track = eastbound()
    track.speed[20:] += 25.0  # possible, 100 s after the first report
    track.altitude[40] = 500.0  # impossible: removed before any window is scored
    extractor = EvidenceExtractor()
    first = track.times[0]

    assert extractor.sharpest_instant(track, first, track.times[-1]) == track.times[20]
    # Outside the period asked, or with nothing in it, the end of the period is given.
    assert extractor.sharpest_instant(track, first + 200, first + 250) == first + 250
    assert extractor.sharpest_instant(track, first - 100, first - 50) == first - 50
