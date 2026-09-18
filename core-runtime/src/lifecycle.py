from __future__ import annotations

from enum import Enum
from threading import RLock


class CoreState(str, Enum):
    SLEEP = "SLEEP"
    LISTEN = "LISTEN"
    THINK = "THINK"
    PLAN = "PLAN"
    ASK = "ASK"
    ACT = "ACT"
    VERIFY = "VERIFY"
    REMEMBER = "REMEMBER"


class InvalidTransition(RuntimeError):
    pass


ALLOWED_TRANSITIONS: dict[CoreState, frozenset[CoreState]] = {
    CoreState.SLEEP: frozenset({
        CoreState.LISTEN,
    }),

    CoreState.LISTEN: frozenset({
        CoreState.THINK,
        CoreState.SLEEP,
    }),

    CoreState.THINK: frozenset({
        CoreState.PLAN,
        CoreState.LISTEN,
    }),

    CoreState.PLAN: frozenset({
        CoreState.ASK,
        CoreState.ACT,
        CoreState.LISTEN,
    }),

    CoreState.ASK: frozenset({
        CoreState.ACT,
        CoreState.LISTEN,
    }),

    CoreState.ACT: frozenset({
        CoreState.VERIFY,
    }),

    CoreState.VERIFY: frozenset({
        CoreState.REMEMBER,
        CoreState.ACT,
        CoreState.LISTEN,
    }),

    CoreState.REMEMBER: frozenset({
        CoreState.LISTEN,
        CoreState.SLEEP,
    }),
}


class CoreLifecycle:
    def __init__(self) -> None:
        self._state = CoreState.SLEEP
        self._lock = RLock()

    @property
    def state(self) -> CoreState:
        with self._lock:
            return self._state

    def can_transition(self, target: CoreState) -> bool:
        with self._lock:
            return target in ALLOWED_TRANSITIONS[self._state]

    def transition(self, target: CoreState) -> tuple[CoreState, CoreState]:
        with self._lock:
            previous = self._state

            if target not in ALLOWED_TRANSITIONS[previous]:
                raise InvalidTransition(
                    f"Invalid CORE transition: "
                    f"{previous.value} -> {target.value}"
                )

            self._state = target
            return previous, target
