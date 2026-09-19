from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any
import json

from events import EventType
from executor import ToolExecutionResult, ToolExecutor, ToolStatus
from lifecycle import CoreState
from memory_engine import MemoryEngine
from planner import MultiStepPlanner, WorkflowPlan
from runtime import CoreRuntime
from storage import MemoryStorage


class WorkflowStatus(str, Enum):
    COMPLETED = "COMPLETED"
    PERMISSION_REQUIRED = "PERMISSION_REQUIRED"
    FAILED = "FAILED"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass(frozen=True)
class WorkflowStepResult:
    index: int
    purpose: str
    tool_result: ToolExecutionResult


@dataclass(frozen=True)
class WorkflowResult:
    status: WorkflowStatus
    goal: str
    plan: WorkflowPlan
    steps: tuple[WorkflowStepResult, ...] = ()
    summary: dict[str, Any] | None = None
    memory_record_id: str | None = None

class MultiStepLoop:
    """
    CORE deterministic multi-step orchestration v0.1.

    One user goal may produce several registered tool calls. Every call still
    crosses ToolExecutor -> PermissionEngine -> verifier -> audit -> memory.
    """

    def __init__(
        self,
        *,
        runtime: CoreRuntime,
        planner: MultiStepPlanner,
        executor: ToolExecutor,
        memory_engine: MemoryEngine,
        memory_storage: MemoryStorage,
        memory_context_limit: int = 20,
    ) -> None:
        self.runtime = runtime
        self.planner = planner
        self.executor = executor
        self.memory_engine = memory_engine
        self.memory_storage = memory_storage
        self.memory_context_limit = memory_context_limit

    def can_handle(self, goal: str) -> bool:
        return self.planner.can_handle(goal)

    def _context(self):
        return self.memory_storage.search(
            status="current",
            limit=self.memory_context_limit,
        )

    @staticmethod
    def _json_safe(value: Any) -> Any:
        return json.loads(
            json.dumps(value, ensure_ascii=False, default=repr)
        )

    def _step_rememberer(
        self,
        goal: str,
        plan: WorkflowPlan,
        step_index: int,
        actor: str,
    ):
        def remember(result: ToolExecutionResult) -> str:
            domain = (
                "RESULTS"
                if result.status == ToolStatus.COMPLETED
                else "FAILURES"
            )
            record = self.memory_engine.create_record(
                domain=domain,
                layer="operational",
                title=(
                    f"workflow:{plan.intent.value}:step-{step_index}:"
                    f"{result.tool}"
                ),
                value={
                    "goal": goal,
                    "actor": actor,
                    "workflow_id": plan.id,
                    "step_index": step_index,
                    "tool": result.tool,
                    "status": result.status.value,
                    "output": self._json_safe(result.output),
                    "verification": result.verification,
                    "permission_decision": result.permission.decision.value,
                    "permission_basis": result.permission.permission_basis,
                },
                source_type="tool",
                confidence=1.0,
                tags=("core-workflow", "verified-tool-result"),
            )
            self.memory_storage.save(record)
            self.runtime.emit(
                EventType.MEMORY_RECORDED,
                payload={
                    "record_id": record.id,
                    "workflow_id": plan.id,
                    "step_index": step_index,
                    "tool": result.tool,
                },
                source="core-orchestrator",
            )
            return record.id

        return remember

    @staticmethod
    def _section(markdown: str, heading: str) -> list[str]:
        lines = markdown.splitlines()
        inside = False
        items: list[str] = []
        target = f"## {heading}".strip().lower()
        for line in lines:
            stripped = line.strip()
            if stripped.lower() == target:
                inside = True
                continue
            if inside and stripped.startswith("## "):
                break
            if inside and stripped.startswith("- "):
                items.append(stripped[2:].strip())
        return items

    def _synthesize(
        self,
        plan: WorkflowPlan,
        step_results: list[WorkflowStepResult],
    ) -> dict[str, Any]:
        outputs = {
            item.tool_result.tool: item.tool_result.output
            for item in step_results
            if item.tool_result.status == ToolStatus.COMPLETED
        }

        if plan.intent.value == "INSPECT_ANDROID_SCREEN":
            foreground = outputs.get("android.foreground.package") or {}
            observed = outputs.get("android.screen.observe") or {}
            package = (
                foreground.get("package")
                if isinstance(foreground, dict)
                else None
            )
            return {
                "foreground_package": package,
                "observed": bool(
                    isinstance(observed, dict)
                    and observed.get("package") == package
                ),
                "node_count": (
                    observed.get("node_count")
                    if isinstance(observed, dict)
                    else None
                ),
                "screenshot_sha256": (
                    observed.get("screenshot_sha256")
                    if isinstance(observed, dict)
                    else None
                ),
                "completed_steps": len(step_results),
                "conclusion": (
                    "Foreground Android package was observed through the "
                    "package-scoped native screen observation path."
                ),
            }

        if plan.intent.value in {
            "INTERACT_ANDROID_SCREEN",
            "TEST_ANDROID_SCREEN_INTERACTION",
        }:
            foreground = outputs.get("android.foreground.package") or {}
            inspected = outputs.get("android.ui.inspect") or {}
            action = outputs.get("android.ui.action") or {}
            package = (
                foreground.get("package")
                if isinstance(foreground, dict)
                else None
            )
            interacted = bool(
                isinstance(action, dict)
                and action.get("before_package") == package
                and action.get("after_package") == package
                and action.get("ui_changed") is True
            )
            return {
                "foreground_package": package,
                "target": plan.parameters.get("target"),
                "visible_node_count": (
                    inspected.get("node_count")
                    if isinstance(inspected, dict)
                    else None
                ),
                "interaction_completed": interacted,
                "completed_steps": len(step_results),
                "conclusion": (
                    "A unique visible Android node was tapped inside the "
                    "verified foreground package."
                    if interacted
                    else
                    "No unique visible node matched the requested target, "
                    "so CORE did not perform a screen action."
                ),
            }

        project = outputs.get("project.status") or {}
        organs = project.get("organs", {}) if isinstance(project, dict) else {}
        missing_organs = sorted(
            name for name, present in organs.items() if present is not True
        )

        state_read = next(
            (
                item.tool_result.output
                for item in step_results
                if item.tool_result.tool == "file.read"
                and isinstance(item.tool_result.output, dict)
                and item.tool_result.output.get("path") == "docs/CORE_STATE.md"
            ),
            {},
        )
        state_text = (
            state_read.get("content", "")
            if isinstance(state_read, dict)
            else ""
        )
        limitations = self._section(state_text, "Known limitations")

        canonical_loaded = any(
            item.tool_result.tool == "file.read"
            and isinstance(item.tool_result.output, dict)
            and item.tool_result.output.get("path")
            == "docs/canonical-spec/05_CORE_ARCHITECTURE.md"
            and bool(item.tool_result.output.get("content"))
            for item in step_results
        )

        if missing_organs:
            conclusion = (
                "Some expected WORLDai organs are absent from the project "
                "structure; inspect those before expanding autonomy."
            )
        elif limitations:
            conclusion = (
                "All expected project organs are present. Remaining work is "
                "captured by the current implementation limitations."
            )
        else:
            conclusion = (
                "All expected project organs are present; no operational "
                "limitations were extracted from CORE_STATE.md."
            )

        return {
            "project": project.get("project", "WORLDai")
            if isinstance(project, dict)
            else "WORLDai",
            "all_expected_present": bool(
                isinstance(project, dict)
                and project.get("all_expected_present") is True
            ),
            "missing_organs": missing_organs,
            "known_limitations": limitations,
            "canonical_architecture_loaded": canonical_loaded,
            "completed_steps": len(step_results),
            "conclusion": conclusion,
        }

    def handle_goal(
        self,
        goal: str,
        *,
        actor: str = "CORE",
        source: str = "user",
    ) -> WorkflowResult:
        if not isinstance(goal, str) or not goal.strip():
            raise ValueError("goal must be a non-empty string")

        if not self.runtime.running:
            self.runtime.start()
        if self.runtime.lifecycle.state != CoreState.LISTEN:
            raise RuntimeError(
                "CORE must be in LISTEN before a workflow; "
                f"current={self.runtime.lifecycle.state.value}"
            )

        self.runtime.emit(
            EventType.MESSAGE,
            payload={"text": goal, "actor": actor, "kind": "workflow"},
            source=source,
        )
        self.runtime.transition(CoreState.THINK)

        context = self._context()
        plan = self.planner.plan(goal, memory_context=context)
        self.runtime.emit(
            EventType.ROUTE_SELECTED,
            payload={
                "route_id": plan.id,
                "intent": plan.intent.value,
                "workflow": True,
                "steps": [step.tool_name for step in plan.steps],
                "memory_records_considered": plan.memory_records_considered,
            },
            source="core-router",
        )

        if not plan.executable:
            self.runtime.transition(CoreState.LISTEN)
            return WorkflowResult(
                status=WorkflowStatus.UNSUPPORTED,
                goal=goal,
                plan=plan,
            )

        completed: list[WorkflowStepResult] = []
        pending = list(plan.steps)
        cursor = 0

        while cursor < len(pending):
            index = cursor + 1
            step = pending[cursor]

            if self.runtime.lifecycle.state == CoreState.LISTEN:
                self.runtime.transition(CoreState.THINK)
            if self.runtime.lifecycle.state != CoreState.THINK:
                raise RuntimeError(
                    "Workflow step must begin from THINK; "
                    f"current={self.runtime.lifecycle.state.value}"
                )
            self.runtime.transition(CoreState.PLAN)

            result = self.executor.execute(
                step.tool_name,
                arguments=step.arguments,
                actor=actor,
                rememberer=self._step_rememberer(
                    goal,
                    plan,
                    index,
                    actor,
                ),
            )
            completed.append(
                WorkflowStepResult(
                    index=index,
                    purpose=step.purpose,
                    tool_result=result,
                )
            )

            effective_plan = replace(plan, steps=tuple(pending))
            if result.status == ToolStatus.PERMISSION_REQUIRED:
                return WorkflowResult(
                    status=WorkflowStatus.PERMISSION_REQUIRED,
                    goal=goal,
                    plan=effective_plan,
                    steps=tuple(completed),
                )
            if result.status != ToolStatus.COMPLETED:
                return WorkflowResult(
                    status=WorkflowStatus.FAILED,
                    goal=goal,
                    plan=effective_plan,
                    steps=tuple(completed),
                )

            additions = self.planner.continue_plan(
                plan,
                (
                    {
                        "tool": item.tool_result.tool,
                        "output": item.tool_result.output,
                    }
                    for item in completed
                    if item.tool_result.status == ToolStatus.COMPLETED
                ),
            )
            existing = {
                (
                    item.tool_name,
                    json.dumps(
                        item.arguments,
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                )
                for item in pending
            }
            for addition in additions:
                key = (
                    addition.tool_name,
                    json.dumps(
                        addition.arguments,
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                )
                if key not in existing:
                    pending.append(addition)
                    existing.add(key)

            cursor += 1

        effective_plan = replace(plan, steps=tuple(pending))
        summary = self._synthesize(effective_plan, completed)
        final = self.memory_engine.create_record(
            domain="RESULTS",
            layer="operational",
            title=f"workflow:{plan.intent.value}:completed",
            value={
                "goal": goal,
                "actor": actor,
                "workflow_id": plan.id,
                "summary": self._json_safe(summary),
                "steps": [
                    {
                        "index": item.index,
                        "purpose": item.purpose,
                        "tool": item.tool_result.tool,
                        "status": item.tool_result.status.value,
                        "memory_record_id": item.tool_result.memory_record_id,
                    }
                    for item in completed
                ],
            },
            source_type="system",
            confidence=1.0,
            tags=("core-workflow", "workflow-summary"),
        )
        self.memory_storage.save(final)
        self.runtime.emit(
            EventType.MEMORY_RECORDED,
            payload={
                "record_id": final.id,
                "workflow_id": plan.id,
                "domain": final.domain,
            },
            source="core-orchestrator",
        )
        self.runtime.emit(
            EventType.CYCLE_COMPLETED,
            payload={
                "route_id": plan.id,
                "workflow": True,
                "steps": len(completed),
                "memory_record_id": final.id,
            },
            source="core-orchestrator",
        )

        return WorkflowResult(
            status=WorkflowStatus.COMPLETED,
            goal=goal,
            plan=effective_plan,
            steps=tuple(completed),
            summary=summary,
            memory_record_id=final.id,
        )
