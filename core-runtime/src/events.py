from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Iterable
import hashlib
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
    LLM_ROUTE_CONSULTED = "LLM_ROUTE_CONSULTED"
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

    Records form a SHA-256 hash chain: each record carries the hash of its
    content plus the hash of its predecessor. read_all() verifies the chain and
    raises ValueError when a stored record was modified or removed. When
    max_bytes is set, the active file rotates to a numbered sealed segment
    before it grows beyond the limit; sealed_retention bounds how many sealed
    segments are kept, and compact() merges sealed segments into one.
    """

    SCHEMA_VERSION = 1
    GENESIS_HASH = "0" * 64
    _BASE_FIELDS = (
        "schema_version",
        "id",
        "type",
        "payload",
        "source",
        "created_at",
    )

    def __init__(
        self,
        path: str | Path,
        *,
        max_bytes: int | None = None,
        sealed_retention: int | None = None,
    ) -> None:
        if max_bytes is not None and max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        if sealed_retention is not None and sealed_retention <= 0:
            raise ValueError("sealed_retention must be positive")
        self.path = Path(path)
        self.max_bytes = max_bytes
        self.sealed_retention = sealed_retention
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self._prev_hash = self._recover_last_hash()

    @staticmethod
    def _canonical(payload: dict[str, Any]) -> bytes:
        return json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

    @staticmethod
    def _entry_hash(prev_hash: str, content: bytes) -> str:
        digest = hashlib.sha256()
        digest.update(prev_hash.encode("ascii"))
        digest.update(content)
        return digest.hexdigest()

    def _sealed_segments(self) -> list[Path]:
        prefix = f"{self.path.stem}-"
        segments = [
            item
            for item in self.path.parent.glob(f"{prefix}*{self.path.suffix}")
            if item.stem[len(prefix):].isdigit()
        ]
        return sorted(segments, key=lambda item: int(item.stem[len(prefix):]))

    def _segments(self) -> list[Path]:
        segments = self._sealed_segments()
        if self.path.exists():
            segments.append(self.path)
        return segments

    def _recover_last_hash(self) -> str:
        last: dict[str, Any] | None = None
        for segment in self._segments():
            with segment.open(encoding="utf-8") as handle:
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
                    last = raw
        if last is None or not isinstance(last.get("integrity"), dict):
            return self.GENESIS_HASH
        return str(last["integrity"]["hash"])

    def _rotate_locked(self) -> None:
        if not self.path.exists():
            return
        prefix = f"{self.path.stem}-"
        next_index = 1
        for segment in self._sealed_segments():
            next_index = max(
                next_index,
                int(segment.stem[len(prefix):]) + 1,
            )
        sealed = self.path.with_name(
            f"{prefix}{next_index:08d}{self.path.suffix}"
        )
        os.replace(self.path, sealed)
        try:
            dir_fd = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass

    def _apply_retention_locked(self) -> None:
        if self.sealed_retention is None:
            return
        segments = self._sealed_segments()
        if len(segments) <= self.sealed_retention:
            return
        for segment in segments[: len(segments) - self.sealed_retention]:
            segment.unlink()

    def append(self, event: CoreEvent) -> None:
        payload = {
            "schema_version": self.SCHEMA_VERSION,
            "id": event.id,
            "type": event.type.value,
            "payload": event.payload,
            "source": event.source,
            "created_at": event.created_at,
        }
        with self._lock:
            if (
                self.max_bytes is not None
                and self.path.exists()
                and self.path.stat().st_size >= self.max_bytes
            ):
                self._rotate_locked()
            content = self._canonical(payload)
            integrity = {
                "prev_hash": self._prev_hash,
                "hash": self._entry_hash(self._prev_hash, content),
            }
            self._prev_hash = integrity["hash"]
            record = dict(payload)
            record["integrity"] = integrity
            encoded = self._canonical(record) + b"\n"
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
            self._apply_retention_locked()

    def compact(self) -> int:
        """Merge sealed segments into one and return the merged record count."""
        with self._lock:
            segments = self._sealed_segments()
            if len(segments) < 2:
                return 0
            merged: list[bytes] = []
            for segment in segments:
                with segment.open("rb") as handle:
                    for line in handle:
                        if line.strip():
                            merged.append(line if line.endswith(b"\n") else line + b"\n")
            target = segments[0]
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                for line in merged:
                    os.write(fd, line)
                os.fsync(fd)
            finally:
                os.close(fd)
            for segment in segments[1:]:
                segment.unlink()
            self._apply_retention_locked()
            return len(merged)

    @staticmethod
    def _decode(raw: dict[str, Any], line_number: int) -> CoreEvent:
        if raw.get("schema_version") != EventJournal.SCHEMA_VERSION:
            raise ValueError("unsupported event journal schema")
        integrity = raw.get("integrity")
        expected = set(EventJournal._BASE_FIELDS)
        allowed = expected | {"integrity"}
        if set(raw) not in (expected, allowed):
            raise ValueError("invalid event journal record fields")
        if "integrity" in raw:
            if not isinstance(integrity, dict) or set(integrity) != {
                "prev_hash",
                "hash",
            }:
                raise ValueError(
                    f"invalid event journal integrity at line {line_number}"
                )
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
        with self._lock:
            return [self._decode(raw, line_number) for raw, _, line_number in self._scan_records()]

    def record_hashes(self) -> list[str]:
        """Verified per-record hashes; legacy records get a deterministic hash."""
        with self._lock:
            hashes: list[str] = []
            for raw, integrity, _ in self._scan_records():
                if integrity is not None:
                    hashes.append(str(integrity["hash"]))
                else:
                    content = self._canonical(
                        {key: raw[key] for key in self._BASE_FIELDS}
                    )
                    hashes.append(self._entry_hash(self.GENESIS_HASH, content))
            return hashes

    def head_state(self) -> dict[str, Any]:
        """Verified anchor state of the journal: head hash, last event, count."""
        with self._lock:
            last_event_id: str | None = None
            for raw, _, _ in self._scan_records():
                last_event_id = str(raw["id"])
            hashes = self.record_hashes()
            return {
                "head_hash": hashes[-1] if hashes else self.GENESIS_HASH,
                "last_event_id": last_event_id,
                "record_count": len(hashes),
            }

    def _scan_records(self) -> list[tuple[dict[str, Any], dict[str, Any] | None, int]]:
        records: list[tuple[dict[str, Any], dict[str, Any] | None, int]] = []
        with self._lock:
            running_hash: str | None = None
            seen_chained = False
            for segment in self._segments():
                with segment.open(encoding="utf-8") as handle:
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
                        integrity = raw.get("integrity")
                        if isinstance(integrity, dict):
                            content = self._canonical(
                                {key: raw[key] for key in self._BASE_FIELDS}
                            )
                            expected_hash = self._entry_hash(
                                str(integrity["prev_hash"]),
                                content,
                            )
                            if expected_hash != integrity["hash"]:
                                raise ValueError(
                                    f"event journal integrity mismatch at line {line_number}"
                                )
                            if (
                                running_hash is not None
                                and integrity["prev_hash"] != running_hash
                            ):
                                raise ValueError(
                                    f"event journal chain broken at line {line_number}"
                                )
                            running_hash = str(integrity["hash"])
                            seen_chained = True
                        else:
                            if seen_chained:
                                raise ValueError(
                                    f"legacy event journal record after chained record at line {line_number}"
                                )
                            running_hash = None
                        records.append((raw, integrity, line_number))
        return records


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
