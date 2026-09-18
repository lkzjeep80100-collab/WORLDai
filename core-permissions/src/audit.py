from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import json


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class AuditRecord:
    action: str
    reason: str
    permission_basis: str | None
    result: str
    verification: str
    affected_systems: tuple[str, ...]
    timestamp: str = field(default_factory=utc_now)


class AuditLog:
    """
    Append-only JSONL audit log.

    This is the first persistence implementation; later it can be
    replaced without changing permission policy.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, record: AuditRecord) -> None:
        payload: dict[str, Any] = asdict(record)
        payload["affected_systems"] = list(
            payload["affected_systems"]
        )

        with self.path.open("a", encoding="utf-8") as f:
            f.write(
                json.dumps(
                    payload,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                + "\n"
            )

    def read_all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []

        records = []

        with self.path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    records.append(json.loads(line))

        return records
