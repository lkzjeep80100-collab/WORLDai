from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable
import unicodedata
import uuid

from registry import ToolRegistry, ToolNotFound


class WorkflowIntent(str, Enum):
    ANALYZE_PROJECT_GAPS = "ANALYZE_PROJECT_GAPS"
    INSPECT_ANDROID_SCREEN = "INSPECT_ANDROID_SCREEN"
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
    Deterministic adaptive planner.

    v0.2 keeps the grounded WORLDai gap-analysis workflow and adds one
    adaptive Android inspection workflow. The Android plan deliberately
    observes the current foreground package first, then derives the exact
    package-scoped screen observation step from that verified result.

    Unknown goals remain unsupported. Tool risk is never supplied here.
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

    ANDROID_INSPECT_PATTERNS = (
        "observe mon telephone",
        "observe mon ecran",
        "regarde mon ecran",
        "inspecte android",
        "inspecte mon telephone",
        "inspect android",
        "look at my screen",
        "observe my phone",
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

    def _intent_for(self, message: str) -> WorkflowIntent:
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
        if wants_analysis or any(
            pattern in normalized for pattern in self.GAP_PATTERNS
        ):
            return WorkflowIntent.ANALYZE_PROJECT_GAPS

        if any(
            pattern in normalized
            for pattern in self.ANDROID_INSPECT_PATTERNS
        ):
            return WorkflowIntent.INSPECT_ANDROID_SCREEN

        return WorkflowIntent.UNSUPPORTED

    def can_handle(self, message: str) -> bool:
        if not isinstance(message, str) or not message.strip():
            return False
        return self._intent_for(message) != WorkflowIntent.UNSUPPORTED

    def plan(
        self,
        message: str,
        *,
        memory_context: Iterable[Any] = (),
    ) -> WorkflowPlan:
        intent = self._intent_for(message)
        memory_count = sum(1 for _ in memory_context)

        if intent == WorkflowIntent.UNSUPPORTED:
            return WorkflowPlan(
                intent=WorkflowIntent.UNSUPPORTED,
                reason="No deterministic multi-step workflow matches this goal",
                memory_records_considered=memory_count,
            )

        if intent == WorkflowIntent.ANALYZE_PROJECT_GAPS:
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
                    arguments={
                        "path": "docs/canonical-spec/05_CORE_ARCHITECTURE.md"
                    },
                    purpose="Read the canonical architecture target",
                ),
            )
            return WorkflowPlan(
                intent=intent,
                steps=steps,
                reason=(
                    "Goal requires multiple observations before a grounded "
                    "project-gap conclusion"
                ),
                memory_records_considered=memory_count,
            )

        required = (
            "android.foreground.package",
            "android.screen.observe",
        )
        if not self._require_tools(required):
            return WorkflowPlan(
                intent=WorkflowIntent.UNSUPPORTED,
                reason="Required Android observation tools are unavailable",
                memory_records_considered=memory_count,
            )

        return WorkflowPlan(
            intent=intent,
            steps=(
                WorkflowStep(
                    tool_name="android.foreground.package",
                    arguments={},
                    purpose=(
                        "Observe the foreground package before deriving any "
                        "package-scoped Android observation"
                    ),
                ),
            ),
            reason=(
                "Android observation must first discover the actual "
                "foreground package, then adapt the next step to that "
                "verified package under the Permission Engine"
            ),
            memory_records_considered=memory_count,
        )

    def continue_plan(
        self,
        plan: WorkflowPlan,
        completed: Iterable[dict[str, Any]],
    ) -> tuple[WorkflowStep, ...]:
        """
        Derive additional steps only from verified completed tool outputs.

        This is intentionally narrow: no model-generated tool names and no
        caller-provided risk or permission scope.
        """
        if plan.intent != WorkflowIntent.INSPECT_ANDROID_SCREEN:
            return ()

        items = list(completed)
        if any(
            item.get("tool") == "android.screen.observe"
            for item in items
        ):
            return ()

        foreground = next(
            (
                item.get("output")
                for item in items
                if item.get("tool") == "android.foreground.package"
            ),
            None,
        )
        package = (
            foreground.get("package")
            if isinstance(foreground, dict)
            else None
        )
        if not isinstance(package, str) or not package:
            return ()

        return (
            WorkflowStep(
                tool_name="android.screen.observe",
                arguments={
                    "expected_package": package,
                    "label": "runtime-v02-adaptive",
                },
                purpose=(
                    "Capture the verified foreground package under an exact "
                    "package-scoped signed permission"
                ),
            ),
        )
