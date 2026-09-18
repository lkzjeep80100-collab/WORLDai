from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from threading import RLock
from typing import Any, Callable
import uuid


class EventType(str, Enum):
    MESSAGE = "MESSAGE"
    FILE_CHANGED = "FILE_CHANGED"
    PROJECT_CHANGED = "PROJECT_CHANGED"
    TIME = "TIME"
    BATTERY = "BATTERY"
    NETWORK = "NETWORK"
    TASK_COMPLETED = "TASK_COMPLETED"
    TASK_FAILED = "TASK_FAILED"

    RUNTIME_STARTED = "RUNTIME_STARTED"
    RUNTIME_STOPPED = "RUNTIME_STOPPED"
    STATE_CHANGED = "STATE_CHANGED"

    TOOL_REQUESTED = "TOOL_REQUESTED"
    TOOL_ALLOWED = "TOOL_ALLOWED"
    TOOL_PERMISSION_REQUIRED = "TOOL_PERMISSION_REQUIRED"
    TOOL_COMPLETED = "TOOL_COMPLETED"
    TOOL_FAILED = "TOOL_FAILED"

    ROUTE_SELECTED = "ROUTE_SELECTED"
    ROUTE_UNSUPPORTED = "ROUTE_UNSUPPORTED"
    MEMORY_RECORDED = "MEMORY_RECORDED"
    CYCLE_COMPLETED = "CYCLE_COMPLETED"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class CoreEvent:
    type: EventType
    payload: dict[str, Any] = field(default_factory=dict)
    source: str = "system"
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=utc_now)


EventHandler = Callable[[CoreEvent], None]


class EventBus:
    """
    Synchronous in-process event bus.

    Deliberately independent from Android, Termux, models
    and external services.
    """

    def __init__(self) -> None:
        self._handlers: dict[
            EventType,
            list[EventHandler],
        ] = {}

        self._wildcard_handlers: list[EventHandler] = []
        self._lock = RLock()

    def subscribe(
        self,
        event_type: EventType,
        handler: EventHandler,
    ) -> None:
        with self._lock:
            handlers = self._handlers.setdefault(event_type, [])

            if handler not in handlers:
                handlers.append(handler)

    def subscribe_all(self, handler: EventHandler) -> None:
        with self._lock:
            if handler not in self._wildcard_handlers:
                self._wildcard_handlers.append(handler)

    def unsubscribe(
        self,
        event_type: EventType,
        handler: EventHandler,
    ) -> None:
        with self._lock:
            handlers = self._handlers.get(event_type, [])

            if handler in handlers:
                handlers.remove(handler)

    def publish(self, event: CoreEvent) -> None:
        with self._lock:
            handlers = list(
                self._handlers.get(event.type, [])
            )
            wildcard = list(self._wildcard_handlers)

        # Execute outside lock so a handler can safely
        # publish another event.
        for handler in handlers:
            handler(event)

        for handler in wildcard:
            handler(event)
