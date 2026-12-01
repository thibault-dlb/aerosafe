from collections import OrderedDict, deque
from collections.abc import Callable, Hashable
from datetime import datetime, timedelta

MAX_TRACKED_PAIRS = 10_000
MAX_TRACKED_ADDRESSES = 10_000

# Failures an address may make, whatever the e-mails, in the lock; see `LoginThrottle`.
DEFAULT_MAX_FAILURES_PER_ADDRESS = 50


class _State:
    """Recent failures of one key, and the end of its block."""

    def __init__(self, max_failures: int) -> None:
        self.failures: deque[datetime] = deque(maxlen=max_failures)
        self.blocked_until: datetime | None = None

    def blocked(self, now: datetime) -> bool:
        return self.blocked_until is not None and now < self.blocked_until


class _Tracker:
    """Blocks a key for `lock` after `max_failures` failures in `lock`.

    The keys stay ordered by their latest failure, so the expired ones come first and pruning
    stops at the first live one. Past `capacity` live keys, the oldest one that is not blocked is
    dropped: memory stays bounded when many keys are tried, and a flood of new keys cannot wash
    away a block that is still running. If every key held is blocked, the oldest one goes anyway:
    the bound on memory comes first.
    """

    def __init__(self, max_failures: int, lock: timedelta, capacity: Callable[[], int]) -> None:
        self._max_failures = max_failures
        self._lock = lock
        self._capacity = capacity
        self.states: OrderedDict[Hashable, _State] = OrderedDict()

    def blocked(self, key: Hashable, now: datetime) -> bool:
        state = self.states.get(key)
        return state is not None and state.blocked(now)

    def record(self, key: Hashable, now: datetime) -> None:
        state = self.states.pop(key, None) or _State(self._max_failures)
        state.failures.append(now)
        if len(state.failures) == self._max_failures and now - state.failures[0] < self._lock:
            # The block runs for the whole lock from the failure that triggers it.
            state.blocked_until = now + self._lock
        self.states[key] = state
        self._prune(now)

    def forget(self, key: Hashable) -> None:
        self.states.pop(key, None)

    def undo_last(self, key: Hashable) -> None:
        """Take back the latest failure of a key: the attempt counted before it was checked
        turned out to be a success."""
        state = self.states.get(key)
        if state is None or not state.failures:
            return
        last = state.failures.pop()
        if state.blocked_until == last + self._lock:
            # That very attempt was the one that blocked the key.
            state.blocked_until = None
        if not state.failures:
            del self.states[key]

    def _prune(self, now: datetime) -> None:
        # A key expires one lock after its latest failure, which also ends any block it has.
        while self.states:
            _key, oldest = next(iter(self.states.items()))
            if now - oldest.failures[-1] < self._lock:
                break
            self.states.popitem(last=False)
        while len(self.states) > self._capacity():
            self._drop_oldest_unblocked(now)

    def _drop_oldest_unblocked(self, now: datetime) -> None:
        for key, state in self.states.items():
            if not state.blocked(now):
                del self.states[key]
                return
        self.states.popitem(last=False)


class LoginThrottle:
    """Blocks an (e-mail, client address) pair for `lock` after `max_failures` failures in `lock`,
    and an address for `lock` after `max_failures_per_address` failures in `lock`, whatever the
    e-mails it tried.

    The pair limit protects one account from a guess. It does nothing against an address that
    tries one password on many e-mails, each pair staying under its limit: the address limit
    stops that, and it is far above what a person does by mistake. A login that succeeds takes
    its attempt back from both counts, so the people sharing an address (a school, a company)
    only count each other's failures.

    shortcut: counters live in memory, so they reset on restart and are not shared between
    API processes; move them to the database or Redis if the API ever runs several workers.
    """

    def __init__(
        self,
        max_failures: int,
        lock: timedelta,
        max_failures_per_address: int = DEFAULT_MAX_FAILURES_PER_ADDRESS,
    ) -> None:
        self._pair_tracker = _Tracker(max_failures, lock, lambda: MAX_TRACKED_PAIRS)
        self._address_tracker = _Tracker(
            max_failures_per_address, lock, lambda: MAX_TRACKED_ADDRESSES
        )

    @property
    def _pairs(self) -> OrderedDict[Hashable, _State]:
        return self._pair_tracker.states

    @property
    def _addresses(self) -> OrderedDict[Hashable, _State]:
        return self._address_tracker.states

    def is_blocked(self, email: str, address: str, now: datetime) -> bool:
        return self._pair_tracker.blocked((email, address), now) or self._address_tracker.blocked(
            address, now
        )

    def record_attempt(self, email: str, address: str, now: datetime) -> None:
        """Count an attempt as a failure; `reset` clears it once the password matches."""
        self._pair_tracker.record((email, address), now)
        self._address_tracker.record(address, now)

    def reset(self, email: str, address: str) -> None:
        self._pair_tracker.forget((email, address))
        self._address_tracker.undo_last(address)
