from datetime import UTC, datetime, timedelta

import jwt
import pytest

from config.auth import AuthSettings
from services.auth.throttle import LoginThrottle
from services.auth.tokens import (
    AccessClaims,
    AccessTokenCodec,
    InvalidTokenError,
    RefreshTokens,
)
from tests.auth_support import SECRET, SETTINGS

NOW = datetime.now(UTC)


def test_an_access_token_round_trips() -> None:
    codec = AccessTokenCodec(SETTINGS)
    claims = AccessClaims("01JBZ0000000000000000000AB", "USER")

    assert codec.decode(codec.encode(claims, NOW)) == claims


@pytest.mark.parametrize(
    "secret, message",
    [
        ("short", "at least 32 characters"),
        ("changeme-changeme-changeme-changeme", "placeholder"),
        ("ChangeMe-and-pad-it-to-32-characters", "placeholder"),
    ],
)
def test_a_weak_secret_is_refused(secret: str, message: str) -> None:
    with pytest.raises(RuntimeError, match=message):
        AccessTokenCodec(AuthSettings(AUTH_JWT_SECRET=secret))


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        jwt.encode({"sub": "x", "role": "USER", "iat": NOW, "exp": NOW}, SECRET, "HS256"),
        jwt.encode(
            {"sub": "x", "role": "USER", "iat": NOW, "exp": NOW + timedelta(minutes=5)},
            "another-secret-with-at-least-32-chars",
            "HS256",
        ),
        jwt.encode({"sub": "x", "exp": NOW + timedelta(minutes=5)}, SECRET, "HS256"),
    ],
)
def test_bad_tokens_are_refused(token: str) -> None:
    with pytest.raises(InvalidTokenError):
        AccessTokenCodec(SETTINGS).decode(token)


def test_the_none_algorithm_is_refused() -> None:
    token = jwt.encode({"sub": "x", "role": "SUPERVISOR"}, None, algorithm="none")

    with pytest.raises(InvalidTokenError):
        AccessTokenCodec(SETTINGS).decode(token)


def test_refresh_tokens_are_random_and_hashed() -> None:
    first, second = RefreshTokens.generate(), RefreshTokens.generate()

    assert first != second
    assert len(RefreshTokens.hash(first)) == 64
    assert RefreshTokens.hash(first) == RefreshTokens.hash(first)


def test_the_throttle_forgets_old_failures() -> None:
    throttle = LoginThrottle(2, timedelta(minutes=15))
    throttle.record_attempt("a@b.c", "ip", NOW)
    throttle.record_attempt("a@b.c", "ip", NOW)

    assert throttle.is_blocked("a@b.c", "ip", NOW)
    assert not throttle.is_blocked("a@b.c", "other-ip", NOW)
    assert not throttle.is_blocked("a@b.c", "ip", NOW + timedelta(minutes=15))


def test_the_throttle_prunes_expired_pairs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("services.auth.throttle.MAX_TRACKED_PAIRS", 2)
    throttle = LoginThrottle(5, timedelta(minutes=15))
    throttle.record_attempt("a@b.c", "ip", NOW)
    throttle.record_attempt("d@e.f", "ip", NOW)

    throttle.record_attempt("g@h.i", "ip", NOW + timedelta(hours=1))

    assert list(throttle._pairs) == [("g@h.i", "ip")]


def test_the_block_lasts_the_whole_lock() -> None:
    throttle = LoginThrottle(5, timedelta(minutes=15))
    throttle.record_attempt("a@b.c", "ip", NOW)
    for second in (56, 57, 58, 59):
        throttle.record_attempt("a@b.c", "ip", NOW + timedelta(minutes=14, seconds=second))
    blocked_at = NOW + timedelta(minutes=14, seconds=59)

    # The first failure leaves the window at 15:00, but the block keeps running.
    assert throttle.is_blocked("a@b.c", "ip", NOW + timedelta(minutes=15))
    assert throttle.is_blocked("a@b.c", "ip", blocked_at + timedelta(minutes=14, seconds=59))
    assert not throttle.is_blocked("a@b.c", "ip", blocked_at + timedelta(minutes=15))


def test_failures_spread_over_more_than_the_lock_do_not_block() -> None:
    throttle = LoginThrottle(2, timedelta(minutes=15))
    throttle.record_attempt("a@b.c", "ip", NOW)
    throttle.record_attempt("a@b.c", "ip", NOW + timedelta(minutes=15))

    assert not throttle.is_blocked("a@b.c", "ip", NOW + timedelta(minutes=15))


def test_the_oldest_live_pair_is_dropped_past_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("services.auth.throttle.MAX_TRACKED_PAIRS", 2)
    throttle = LoginThrottle(5, timedelta(minutes=15))
    for minute, email in enumerate(("a@b.c", "d@e.f", "g@h.i")):
        throttle.record_attempt(email, "ip", NOW + timedelta(minutes=minute))

    assert list(throttle._pairs) == [("d@e.f", "ip"), ("g@h.i", "ip")]


def test_a_block_that_is_still_running_is_not_dropped_to_make_room(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("services.auth.throttle.MAX_TRACKED_PAIRS", 2)
    throttle = LoginThrottle(2, timedelta(minutes=15))
    throttle.record_attempt("victim@b.c", "ip", NOW)
    throttle.record_attempt("victim@b.c", "ip", NOW)
    assert throttle.is_blocked("victim@b.c", "ip", NOW)

    # Many other pairs come after: they must not wash the block away.
    for index in range(10):
        throttle.record_attempt(f"flood{index}@b.c", "ip", NOW + timedelta(seconds=index + 1))

    assert throttle.is_blocked("victim@b.c", "ip", NOW + timedelta(seconds=11))
    assert len(throttle._pairs) == 2


def test_the_oldest_pair_goes_anyway_when_every_pair_is_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("services.auth.throttle.MAX_TRACKED_PAIRS", 2)
    throttle = LoginThrottle(1, timedelta(minutes=15))
    for index in range(4):
        throttle.record_attempt(f"user{index}@b.c", "ip", NOW + timedelta(seconds=index))

    # The memory stays bounded, the oldest blocks being the ones lost.
    assert list(throttle._pairs) == [("user2@b.c", "ip"), ("user3@b.c", "ip")]


def test_an_address_that_tries_many_accounts_is_blocked() -> None:
    throttle = LoginThrottle(5, timedelta(minutes=15), max_failures_per_address=3)
    for index in range(3):
        throttle.record_attempt(f"user{index}@b.c", "bad-ip", NOW)

    # Each pair made one failure, far under its own limit, but the address made three.
    assert not throttle.is_blocked("user0@b.c", "other-ip", NOW)
    assert throttle.is_blocked("someone-else@b.c", "bad-ip", NOW)
    assert not throttle.is_blocked("someone-else@b.c", "bad-ip", NOW + timedelta(minutes=15))


def test_a_login_that_succeeds_takes_its_attempt_back_from_the_address() -> None:
    throttle = LoginThrottle(5, timedelta(minutes=15), max_failures_per_address=3)
    for index in range(10):
        throttle.record_attempt(f"user{index}@b.c", "shared-ip", NOW)
        throttle.reset(f"user{index}@b.c", "shared-ip")

    assert not throttle.is_blocked("user0@b.c", "shared-ip", NOW)
    assert not throttle._addresses


def test_the_attempt_that_blocked_an_address_and_then_succeeded_does_not_leave_it_blocked() -> None:
    throttle = LoginThrottle(5, timedelta(minutes=15), max_failures_per_address=2)
    throttle.record_attempt("a@b.c", "ip", NOW)
    throttle.record_attempt("d@e.f", "ip", NOW)
    assert throttle.is_blocked("g@h.i", "ip", NOW)

    throttle.reset("d@e.f", "ip")

    assert not throttle.is_blocked("g@h.i", "ip", NOW)


def test_the_addresses_tracked_stay_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("services.auth.throttle.MAX_TRACKED_ADDRESSES", 3)
    throttle = LoginThrottle(5, timedelta(minutes=15))
    for index in range(10):
        throttle.record_attempt("a@b.c", f"ip{index}", NOW + timedelta(seconds=index))

    assert len(throttle._addresses) == 3
