from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Iterable
import json
import os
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


class EventJournal:
    """
    Durable append-only JSONL journal for runtime events.

    The journal is transport-neutral and contains only event data. It does not
    authorize actions and replay never republishes events through the bus.
    """

    SCHEMA_VERSION = 1

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()

    def append(self, event: CoreEvent) -> None:
        payload = {
            "schema_version": self.SCHEMA_VERSION,
            "id": event.id,
            "type": event.type.value,
            "payload": event.payload,
            "source": event.source,
            "created_at": event.created_at,
        }
        encoded = (
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")
        with self._lock:
            fd = os.open(
                self.path,
                os.O_WRONLY | os.O_CREAT | os.O_APPEND,
                0o600,
            )
            try:
                os.write(fd, encoded)
                os.fsync(fd)
            finally:
                os.close(fd)

    @staticmethod
    def _decode(raw: dict[str, Any]) -> CoreEvent:
        if raw.get("schema_version") != EventJournal.SCHEMA_VERSION:
            raise ValueError("unsupported event journal schema")
        expected = {
            "schema_version",
            "id",
            "type",
            "payload",
            "source",
            "created_at",
        }
        if set(raw) != expected:
            raise ValueError("invalid event journal record fields")
        if not isinstance(raw["payload"], dict):
            raise ValueError("event payload must be an object")
        return CoreEvent(
            id=str(raw["id"]),
            type=EventType(raw["type"]),
            payload=dict(raw["payload"]),
            source=str(raw["source"]),
            created_at=str(raw["created_at"]),
        )

    def read_all(self) -> list[CoreEvent]:
        if not self.path.exists():
            return []
        events: list[CoreEvent] = []
        with self._lock:
            with self.path.open(encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, start=1):
                    if not line.strip():
                        continue
                    try:
                        raw = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise ValueError(
                            f"invalid event journal JSON at line {line_number}"
                        ) from exc
                    if not isinstance(raw, dict):
                        raise ValueError(
                            f"invalid event journal record at line {line_number}"
                        )
                    events.append(self._decode(raw))
        return events


class EventBus:
    """
    Synchronous in-process event bus with optional durable journaling.

    Journal append occurs before handlers run. Replay invokes a supplied
    observer directly, so replay cannot recursively create new journal entries.
    """

    def __init__(self, journal: EventJournal | None = None) -> None:
        self._handlers: dict[EventType, list[EventHandler]] = {}
        self._wildcard_handlers: list[EventHandler] = []
        self._lock = RLock()
        self.journal = journal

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
        if self.journal is not None:
            self.journal.append(event)

        with self._lock:
            handlers = list(self._handlers.get(event.type, []))
            wildcard = list(self._wildcard_handlers)

        for handler in handlers:
            handler(event)

        for handler in wildcard:
            handler(event)

    def replay(
        self,
        handler: EventHandler,
        *,
        event_types: Iterable[EventType] | None = None,
    ) -> int:
        if self.journal is None:
            return 0
        allowed = set(event_types) if event_types is not None else None
        replayed = 0
        for event in self.journal.read_all():
            if allowed is not None and event.type not in allowed:
                continue
            handler(event)
            replayed += 1
        return replayed
