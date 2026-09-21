from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any
import hashlib
import json
import os


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False))


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(
        _json_safe(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class WorkflowJournalStatus(str, Enum):
    ACTIVE = "ACTIVE"
    WAITING_PERMISSION = "WAITING_PERMISSION"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class WorkflowJournalStepStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    WAITING_PERMISSION = "WAITING_PERMISSION"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class WorkflowJournalStep:
    index: int
    tool: str
    arguments: dict[str, Any]
    purpose: str
    step_key: str
    status: WorkflowJournalStepStatus = WorkflowJournalStepStatus.PENDING
    output: Any = None
    verification: str | None = None
    permission_decision: str | None = None
    permission_basis: str | None = None
    permission_risk: int | None = None
    memory_record_id: str | None = None
    agent: str | None = None
    proposal_id: str | None = None
    transaction_id: str | None = None
    execution_mode: str | None = None
    error: str | None = None
    attempts: int = 0
    updated_at: str = field(default_factory=utc_now)

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return _json_safe(data)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "WorkflowJournalStep":
        data = dict(raw)
        data["status"] = WorkflowJournalStepStatus(data["status"])
        return cls(**data)


@dataclass(frozen=True)
class WorkflowJournal:
    id: str
    goal: str
    actor: str
    source: str
    intent: str
    reason: str
    parameters: dict[str, Any]
    memory_records_considered: int
    status: WorkflowJournalStatus
    steps: tuple[WorkflowJournalStep, ...]
    summary: dict[str, Any] | None = None
    memory_record_id: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "goal": self.goal,
            "actor": self.actor,
            "source": self.source,
            "intent": self.intent,
            "reason": self.reason,
            "parameters": _json_safe(self.parameters),
            "memory_records_considered": self.memory_records_considered,
            "status": self.status.value,
            "steps": [step.as_dict() for step in self.steps],
            "summary": _json_safe(self.summary),
            "memory_record_id": self.memory_record_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "WorkflowJournal":
        return cls(
            id=raw["id"],
            goal=raw["goal"],
            actor=raw["actor"],
            source=raw["source"],
            intent=raw["intent"],
            reason=raw.get("reason", ""),
            parameters=dict(raw.get("parameters") or {}),
            memory_records_considered=int(raw.get("memory_records_considered", 0)),
            status=WorkflowJournalStatus(raw["status"]),
            steps=tuple(
                WorkflowJournalStep.from_dict(item)
                for item in raw.get("steps", [])
            ),
            summary=raw.get("summary"),
            memory_record_id=raw.get("memory_record_id"),
            created_at=raw.get("created_at") or utc_now(),
            updated_at=raw.get("updated_at") or utc_now(),
        )


class WorkflowJournalStore:
    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def step_key(index: int, tool: str, arguments: dict[str, Any]) -> str:
        return _canonical_hash({
            "index": index,
            "tool": tool,
            "arguments": arguments,
        })

    def _path(self, workflow_id: str) -> Path:
        if not isinstance(workflow_id, str) or not workflow_id.strip():
            raise ValueError("workflow_id must be non-empty")
        if "/" in workflow_id or "\\" in workflow_id or ".." in workflow_id:
            raise ValueError("invalid workflow_id")
        return self.directory / f"{workflow_id}.json"

    def exists(self, workflow_id: str) -> bool:
        return self._path(workflow_id).is_file()

    def save(self, journal: WorkflowJournal) -> WorkflowJournal:
        updated = replace(journal, updated_at=utc_now())
        path = self._path(updated.id)
        temp = path.with_suffix(".tmp")
        payload = json.dumps(
            updated.as_dict(),
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, payload.encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temp, path)
        return updated

    def load(self, workflow_id: str) -> WorkflowJournal:
        raw = json.loads(self._path(workflow_id).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("invalid workflow journal")
        return WorkflowJournal.from_dict(raw)

    def create(
        self,
        *,
        workflow_id: str,
        goal: str,
        actor: str,
        source: str,
        plan,
    ) -> WorkflowJournal:
        if self.exists(workflow_id):
            existing = self.load(workflow_id)
            if (
                existing.goal != goal
                or existing.actor != actor
                or existing.intent != plan.intent.value
            ):
                raise ValueError(
                    "workflow_id already exists with different workflow identity"
                )
            return existing
        steps = tuple(
            WorkflowJournalStep(
                index=index,
                tool=step.tool_name,
                arguments=_json_safe(dict(step.arguments)),
                purpose=step.purpose,
                step_key=self.step_key(index, step.tool_name, step.arguments),
            )
            for index, step in enumerate(plan.steps, start=1)
        )
        return self.save(WorkflowJournal(
            id=workflow_id,
            goal=goal,
            actor=actor,
            source=source,
            intent=plan.intent.value,
            reason=plan.reason,
            parameters=_json_safe(dict(plan.parameters)),
            memory_records_considered=plan.memory_records_considered,
            status=WorkflowJournalStatus.ACTIVE,
            steps=steps,
        ))

    def append_step(
        self,
        journal: WorkflowJournal,
        *,
        tool: str,
        arguments: dict[str, Any],
        purpose: str,
    ) -> WorkflowJournal:
        index = len(journal.steps) + 1
        key = self.step_key(index, tool, arguments)
        for step in journal.steps:
            if step.step_key == key:
                return journal
        updated = replace(
            journal,
            steps=journal.steps + (
                WorkflowJournalStep(
                    index=index,
                    tool=tool,
                    arguments=_json_safe(dict(arguments)),
                    purpose=purpose,
                    step_key=key,
                ),
            ),
            status=WorkflowJournalStatus.ACTIVE,
        )
        return self.save(updated)

    def update_step(
        self,
        journal: WorkflowJournal,
        index: int,
        **changes: Any,
    ) -> WorkflowJournal:
        if not 1 <= index <= len(journal.steps):
            raise IndexError("workflow journal step index out of range")
        steps = list(journal.steps)
        current = steps[index - 1]
        if "status" in changes and isinstance(changes["status"], str):
            changes["status"] = WorkflowJournalStepStatus(changes["status"])
        changes["updated_at"] = utc_now()
        steps[index - 1] = replace(current, **changes)
        return self.save(replace(journal, steps=tuple(steps)))

    def finalize(
        self,
        journal: WorkflowJournal,
        *,
        status: WorkflowJournalStatus,
        summary: dict[str, Any] | None = None,
        memory_record_id: str | None = None,
    ) -> WorkflowJournal:
        return self.save(replace(
            journal,
            status=status,
            summary=_json_safe(summary),
            memory_record_id=memory_record_id,
        ))

    def list_ids(self) -> tuple[str, ...]:
        return tuple(sorted(path.stem for path in self.directory.glob("*.json")))
