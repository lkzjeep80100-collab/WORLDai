from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable
import unicodedata
import uuid

from registry import ToolRegistry, ToolNotFound


class WorkflowIntent(str, Enum):
    ANALYZE_PROJECT_GAPS = "ANALYZE_PROJECT_GAPS"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass(frozen=True)
class WorkflowStep:
    tool_name: str
    arguments: dict[str, Any]
    purpose: str


@dataclass(frozen=True)
class WorkflowPlan:
    intent: WorkflowIntent
    steps: tuple[WorkflowStep, ...] = field(default_factory=tuple)
    reason: str = ""
    memory_records_considered: int = 0
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @property
    def executable(self) -> bool:
        return bool(self.steps)

def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    without_marks = "".join(
        ch for ch in normalized if not unicodedata.combining(ch)
    )
    return " ".join(without_marks.lower().strip().split())


class MultiStepPlanner:
    """
    Deterministic multi-step planner v0.1.

    It intentionally supports one narrow workflow first: inspect WORLDai's
    current state and compare it with its operational/canonical architecture
    documentation. Every step still targets a registered tool.
    """

    GAP_PATTERNS = (
        "analyse worldai",
        "analyse le projet worldai",
        "analyse l etat de worldai",
        "analyse l'etat de worldai",
        "dis moi ce qu il manque",
        "dis-moi ce qu il manque",
        "what is missing from worldai",
        "analyze worldai",
    )

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def _require_tools(self, names: tuple[str, ...]) -> bool:
        try:
            for name in names:
                self.registry.get(name)
        except ToolNotFound:
            return False
        return True

    def can_handle(self, message: str) -> bool:
        if not isinstance(message, str) or not message.strip():
            return False
        normalized = _normalize(message)
        wants_analysis = (
            "worldai" in normalized
            and (
                "analyse" in normalized
                or "analyze" in normalized
                or "manque" in normalized
                or "missing" in normalized
            )
        )
        return wants_analysis or any(
            pattern in normalized for pattern in self.GAP_PATTERNS
        )

    def plan(
        self,
        message: str,
        *,
        memory_context: Iterable[Any] = (),
    ) -> WorkflowPlan:
        if not self.can_handle(message):
            return WorkflowPlan(
                intent=WorkflowIntent.UNSUPPORTED,
                reason="No deterministic multi-step workflow matches this goal",
                memory_records_considered=sum(1 for _ in memory_context),
            )

        memory_count = sum(1 for _ in memory_context)
        required = ("project.status", "file.read")
        if not self._require_tools(required):
            return WorkflowPlan(
                intent=WorkflowIntent.UNSUPPORTED,
                reason="Required registered tools are unavailable",
                memory_records_considered=memory_count,
            )

        steps = (
            WorkflowStep(
                tool_name="project.status",
                arguments={},
                purpose="Inspect the actual WORLDai project organ state",
            ),
            WorkflowStep(
                tool_name="file.read",
                arguments={"path": "docs/CORE_STATE.md"},
                purpose="Read the current operational implementation state",
            ),
            WorkflowStep(
                tool_name="file.read",
                arguments={"path": "docs/canonical-spec/05_CORE_ARCHITECTURE.md"},
                purpose="Read the canonical architecture target",
            ),
        )
        return WorkflowPlan(
            intent=WorkflowIntent.ANALYZE_PROJECT_GAPS,
            steps=steps,
            reason=(
                "Goal requires multiple observations before a grounded "
                "project-gap conclusion"
            ),
            memory_records_considered=memory_count,
        )
