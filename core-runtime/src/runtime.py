from __future__ import annotations

from pathlib import Path
from threading import RLock

from events import CoreEvent, EventBus, EventJournal, EventType
from lifecycle import CoreLifecycle, CoreState


class RuntimeNotRunning(RuntimeError):
    pass


class CoreRuntime:
    """
    Minimal model-independent CORE runtime.

    Identity and Memory are separate organs.
    Models, tools, permissions and Android bridges will attach
    through explicit interfaces later.
    """

    def __init__(self, event_journal_path: str | Path | None = None) -> None:
        self.lifecycle = CoreLifecycle()
        journal = (
            EventJournal(event_journal_path)
            if event_journal_path is not None
            else None
        )
        self.events = EventBus(journal=journal)

        self._running = False
        self._lock = RLock()

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    def start(self) -> None:
        with self._lock:
            if self._running:
                return

            self._running = True

        self.events.publish(
            CoreEvent(
                type=EventType.RUNTIME_STARTED,
                payload={
                    "state": self.lifecycle.state.value,
                },
                source="core-runtime",
            )
        )

        self.transition(CoreState.LISTEN)

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return

        current = self.lifecycle.state

        # Return safely to LISTEN before sleeping when required.
        if current == CoreState.REMEMBER:
            self.transition(CoreState.SLEEP)

        elif current == CoreState.LISTEN:
            self.transition(CoreState.SLEEP)

        elif current != CoreState.SLEEP:
            raise RuntimeError(
                "CORE cannot stop safely from "
                f"{current.value}; current work must finish first"
            )

        self.events.publish(
            CoreEvent(
                type=EventType.RUNTIME_STOPPED,
                payload={
                    "state": self.lifecycle.state.value,
                },
                source="core-runtime",
            )
        )

        with self._lock:
            self._running = False

    def transition(self, target: CoreState) -> None:
        if not self.running:
            raise RuntimeNotRunning(
                "CORE runtime is not running"
            )

        previous, current = self.lifecycle.transition(target)

        self.events.publish(
            CoreEvent(
                type=EventType.STATE_CHANGED,
                payload={
                    "from": previous.value,
                    "to": current.value,
                },
                source="core-runtime",
            )
        )

    def emit(
        self,
        event_type: EventType,
        *,
        payload: dict | None = None,
        source: str = "external",
    ) -> CoreEvent:

        if not self.running:
            raise RuntimeNotRunning(
                "Cannot emit event while CORE runtime is stopped"
            )

        event = CoreEvent(
            type=event_type,
            payload=payload or {},
            source=source,
        )

        self.events.publish(event)
        return event
