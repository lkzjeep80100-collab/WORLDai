from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any
import json

from events import EventType
from executor import ToolExecutionResult, ToolExecutor, ToolStatus
from lifecycle import CoreState
from memory_engine import MemoryEngine
from permissions import PermissionDecision, PermissionResult, RiskLevel
from planner import MultiStepPlanner, WorkflowIntent, WorkflowPlan, WorkflowStep
from runtime import CoreRuntime
from storage import MemoryStorage
from workflow_journal import (
    WorkflowJournal,
    WorkflowJournalStatus,
    WorkflowJournalStepStatus,
    WorkflowJournalStore,
)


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
        journal_store: WorkflowJournalStore | None = None,
        memory_context_limit: int = 20,
        llm_planner: Any | None = None,
    ) -> None:
        self.runtime = runtime
        self.planner = planner
        self.executor = executor
        self.memory_engine = memory_engine
        self.memory_storage = memory_storage
        self.journal_store = journal_store
        self.memory_context_limit = memory_context_limit
        self.llm_planner = llm_planner

    def can_handle(self, goal: str) -> bool:
        return self.planner.can_handle(goal) or (
            self.llm_planner is not None and self.llm_planner.can_handle(goal)
        )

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
    def _plan_from_journal(journal: WorkflowJournal) -> WorkflowPlan:
        return WorkflowPlan(
            intent=WorkflowIntent(journal.intent),
            steps=tuple(
                WorkflowStep(
                    tool_name=step.tool,
                    arguments=dict(step.arguments),
                    purpose=step.purpose,
                )
                for step in journal.steps
            ),
            reason=journal.reason,
            memory_records_considered=journal.memory_records_considered,
            parameters=dict(journal.parameters),
            id=journal.id,
        )

    @staticmethod
    def _replayed_result(
        journal: WorkflowJournal,
        step,
    ) -> WorkflowStepResult:
        try:
            risk = RiskLevel(step.permission_risk or 0)
        except ValueError:
            risk = RiskLevel.OBSERVATION
        permission = PermissionResult(
            request_id=f"workflow-journal:{journal.id}:{step.index}",
            decision=PermissionDecision.ALLOW,
            reason="Replayed from durable verified workflow journal",
            permission_basis=step.permission_basis,
            risk=risk,
        )
        result = ToolExecutionResult(
            tool=step.tool,
            status=ToolStatus.COMPLETED,
            permission=permission,
            output=step.output,
            verification=step.verification or "journal-verified",
            memory_record_id=step.memory_record_id,
        )
        return WorkflowStepResult(
            index=step.index,
            purpose=step.purpose,
            tool_result=result,
        )

    def _completed_from_journal(
        self,
        journal: WorkflowJournal,
    ) -> list[WorkflowStepResult]:
        return [
            self._replayed_result(journal, step)
            for step in journal.steps
            if step.status == WorkflowJournalStepStatus.COMPLETED
        ]

    def _sync_journal_continuation(
        self,
        plan: WorkflowPlan,
        journal: WorkflowJournal,
        completed: list[WorkflowStepResult],
    ) -> tuple[WorkflowPlan, WorkflowJournal]:
        if self.journal_store is None:
            return plan, journal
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
                item.tool,
                json.dumps(
                    item.arguments,
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            )
            for item in journal.steps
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
            if key in existing:
                continue
            journal = self.journal_store.append_step(
                journal,
                tool=addition.tool_name,
                arguments=dict(addition.arguments),
                purpose=addition.purpose,
            )
            existing.add(key)
        return self._plan_from_journal(journal), journal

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

        if plan.intent.value == "LLM_GOAL":
            return {
                "intent": "LLM_GOAL",
                "steps_planned": len(plan.steps),
                "completed_steps": len(step_results),
                "tools": [item.tool_result.tool for item in step_results],
                "conclusion": (
                    "Model-planned workflow completed; every step crossed the "
                    "registered tool registry and the permission engine."
                ),
            }

        if plan.intent.value == "GOAL_CORE_BROWSER_NAVIGATION":
            observations = [
                item.tool_result.output
                for item in step_results
                if item.tool_result.tool == "interaction.observe"
                and item.tool_result.status == ToolStatus.COMPLETED
                and isinstance(item.tool_result.output, dict)
            ]
            actions = [
                item.tool_result.output
                for item in step_results
                if item.tool_result.tool == "interaction.perform"
                and item.tool_result.status == ToolStatus.COMPLETED
                and isinstance(item.tool_result.output, dict)
            ]
            terminal_labels = {
                str(item).strip().casefold()
                for item in (plan.parameters.get("terminal_labels") or ())
            }
            terminal_label = None
            for observation in observations:
                raw = observation.get("raw")
                if not isinstance(raw, list):
                    continue
                for element in raw:
                    if not isinstance(element, dict):
                        continue
                    for value in (
                        element.get("text"),
                        element.get("aria_label"),
                    ):
                        if (
                            isinstance(value, str)
                            and value.strip().casefold() in terminal_labels
                        ):
                            terminal_label = value.strip()
                            break
                    if terminal_label is not None:
                        break
                if terminal_label is not None:
                    break
            clicked = [
                (item.get("action_result") or {}).get("text")
                for item in actions
                if isinstance(item.get("action_result"), dict)
                and (item.get("action_result") or {}).get("text")
            ]
            scrolls = sum(
                1 for item in actions
                if item.get("action_kind") == "swipe"
            )
            reached = terminal_label is not None
            return {
                "objective_id": plan.parameters.get("objective_id"),
                "objective_reached": reached,
                "terminal_label": terminal_label,
                "expected_package": plan.parameters.get("expected_package"),
                "observations": len(observations),
                "actions_performed": len(actions),
                "clicked_labels": clicked,
                "scrolls_performed": scrolls,
                "max_cycles": plan.parameters.get("max_cycles"),
                "max_scrolls": plan.parameters.get("max_scrolls"),
                "extended_reversible_policy": bool(
                    plan.parameters.get("extended_reversible_policy")
                ),
                "terminated_safely": True,
                "completed_steps": len(step_results),
                "conclusion": (
                    "Goal-directed CORE Browser mission reached its verified "
                    "terminal condition."
                    if reached
                    else
                    "Goal-directed CORE Browser mission stopped safely before "
                    "the terminal condition was reached."
                ),
            }

        if plan.intent.value == "ADAPTIVE_CORE_BROWSER_NAVIGATION":
            observations = [
                item.tool_result.output
                for item in step_results
                if item.tool_result.tool == "interaction.observe"
                and item.tool_result.status == ToolStatus.COMPLETED
                and isinstance(item.tool_result.output, dict)
            ]
            actions = [
                item.tool_result.output
                for item in step_results
                if item.tool_result.tool == "interaction.perform"
                and item.tool_result.status == ToolStatus.COMPLETED
                and isinstance(item.tool_result.output, dict)
            ]
            clicked = [
                (item.get("action_result") or {}).get("text")
                for item in actions
                if isinstance(item.get("action_result"), dict)
                and (item.get("action_result") or {}).get("text")
            ]
            scrolls = sum(
                1 for item in actions
                if item.get("action_kind") == "swipe"
            )
            return {
                "expected_package": plan.parameters.get("expected_package"),
                "observations": len(observations),
                "actions_performed": len(actions),
                "clicked_labels": clicked,
                "scrolls_performed": scrolls,
                "max_cycles": plan.parameters.get("max_cycles"),
                "max_scrolls": plan.parameters.get("max_scrolls"),
                "extended_reversible_policy": bool(
                    plan.parameters.get("extended_reversible_policy")
                ),
                "terminated_safely": True,
                "completed_steps": len(step_results),
                "conclusion": (
                    "Adaptive CORE Browser mission stopped within its extended "
                    "reversible-navigation policy."
                ),
            }

        if plan.intent.value == "VERIFY_CORE_BROWSER_INTERACTION":
            observations = [
                item.tool_result.output
                for item in step_results
                if item.tool_result.tool == "interaction.observe"
                and item.tool_result.status == ToolStatus.COMPLETED
                and isinstance(item.tool_result.output, dict)
            ]
            action = next(
                (
                    item.tool_result.output
                    for item in step_results
                    if item.tool_result.tool == "interaction.perform"
                    and item.tool_result.status == ToolStatus.COMPLETED
                    and isinstance(item.tool_result.output, dict)
                ),
                {},
            )
            package = plan.parameters.get("expected_package")
            action_verified = bool(
                isinstance(action, dict)
                and action.get("postcondition_met") is True
                and (
                    (action.get("action_result") or {}).get("package_after")
                    if isinstance(action.get("action_result"), dict)
                    else None
                )
                == package
            )
            return {
                "expected_package": package,
                "pre_observed": len(observations) >= 1,
                "post_observed": len(observations) >= 2,
                "action_verified": action_verified,
                "completed_steps": len(step_results),
                "conclusion": (
                    "Durable CORE Browser interaction mission completed with "
                    "native atomic foreground verification."
                    if action_verified and len(observations) >= 2
                    else
                    "Durable CORE Browser interaction mission did not complete "
                    "all verified stages."
                ),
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
        workflow_id: str | None = None,
    ) -> WorkflowResult:
        if not isinstance(goal, str) or not goal.strip():
            raise ValueError("goal must be a non-empty string")

        journal = None
        plan = None
        completed: list[WorkflowStepResult] = []

        if (
            self.journal_store is not None
            and workflow_id is not None
            and self.journal_store.exists(workflow_id)
        ):
            journal = self.journal_store.load(workflow_id)
            if journal.goal != goal or journal.actor != actor:
                raise ValueError(
                    "persisted workflow identity does not match goal/actor"
                )
            plan = self._plan_from_journal(journal)
            completed = self._completed_from_journal(journal)
            if journal.status == WorkflowJournalStatus.COMPLETED:
                return WorkflowResult(
                    status=WorkflowStatus.COMPLETED,
                    goal=goal,
                    plan=plan,
                    steps=tuple(completed),
                    summary=journal.summary,
                    memory_record_id=journal.memory_record_id,
                )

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

        if plan is None:
            context = self._context()
            plan = self.planner.plan(goal, memory_context=context)
            if (
                plan.intent is WorkflowIntent.UNSUPPORTED
                and self.llm_planner is not None
            ):
                proposal = self.llm_planner.propose(
                    goal, memory_context=context
                )
                self.runtime.emit(
                    EventType.LLM_ROUTE_CONSULTED,
                    payload={
                        "used": proposal.plan is not None,
                        "rejected_reason": proposal.rejected_reason,
                        "kind": "workflow",
                    },
                    source="core-router",
                )
                if proposal.plan is not None and proposal.plan.executable:
                    plan = proposal.plan
            if workflow_id is not None:
                plan = replace(plan, id=workflow_id)

        self.runtime.emit(
            EventType.ROUTE_SELECTED,
            payload={
                "route_id": plan.id,
                "intent": plan.intent.value,
                "workflow": True,
                "steps": [step.tool_name for step in plan.steps],
                "memory_records_considered": plan.memory_records_considered,
                "resumed": journal is not None,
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

        if self.journal_store is not None and journal is None:
            journal = self.journal_store.create(
                workflow_id=plan.id,
                goal=goal,
                actor=actor,
                source=source,
                plan=plan,
            )

        if journal is not None:
            for stored in journal.steps:
                if stored.status not in {
                    WorkflowJournalStepStatus.RUNNING,
                    WorkflowJournalStepStatus.FAILED,
                }:
                    continue
                definition = self.executor.registry.get(stored.tool)
                if definition.risk == RiskLevel.OBSERVATION:
                    journal = self.journal_store.update_step(
                        journal,
                        stored.index,
                        status=WorkflowJournalStepStatus.PENDING,
                        error=None,
                    )
                    journal = self.journal_store.save(
                        replace(
                            journal,
                            status=WorkflowJournalStatus.ACTIVE,
                        )
                    )
                    continue
                journal = self.journal_store.finalize(
                    journal,
                    status=WorkflowJournalStatus.FAILED,
                )
                self.runtime.transition(CoreState.LISTEN)
                return WorkflowResult(
                    status=WorkflowStatus.FAILED,
                    goal=goal,
                    plan=self._plan_from_journal(journal),
                    steps=tuple(self._completed_from_journal(journal)),
                )

            completed = self._completed_from_journal(journal)
            plan, journal = self._sync_journal_continuation(
                self._plan_from_journal(journal),
                journal,
                completed,
            )

        pending = list(plan.steps)
        cursor = 0

        while cursor < len(pending):
            index = cursor + 1
            step = pending[cursor]

            if journal is not None:
                stored = journal.steps[index - 1]
                if stored.status == WorkflowJournalStepStatus.COMPLETED:
                    cursor += 1
                    continue

            if self.runtime.lifecycle.state == CoreState.LISTEN:
                self.runtime.transition(CoreState.THINK)
            if self.runtime.lifecycle.state != CoreState.THINK:
                raise RuntimeError(
                    "Workflow step must begin from THINK; "
                    f"current={self.runtime.lifecycle.state.value}"
                )
            self.runtime.transition(CoreState.PLAN)

            if journal is not None:
                stored = journal.steps[index - 1]
                journal = self.journal_store.update_step(
                    journal,
                    index,
                    status=WorkflowJournalStepStatus.RUNNING,
                    attempts=stored.attempts + 1,
                    error=None,
                )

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
            current_result = WorkflowStepResult(
                index=index,
                purpose=step.purpose,
                tool_result=result,
            )

            if journal is not None:
                common = {
                    "permission_decision": result.permission.decision.value,
                    "permission_basis": result.permission.permission_basis,
                    "permission_risk": int(result.permission.risk),
                    "verification": result.verification,
                    "memory_record_id": result.memory_record_id,
                    "error": result.error,
                }
                if result.status == ToolStatus.PERMISSION_REQUIRED:
                    journal = self.journal_store.update_step(
                        journal,
                        index,
                        status=WorkflowJournalStepStatus.WAITING_PERMISSION,
                        **common,
                    )
                    journal = self.journal_store.save(
                        replace(
                            journal,
                            status=WorkflowJournalStatus.WAITING_PERMISSION,
                        )
                    )
                elif result.status == ToolStatus.COMPLETED:
                    journal = self.journal_store.update_step(
                        journal,
                        index,
                        status=WorkflowJournalStepStatus.COMPLETED,
                        output=self._json_safe(result.output),
                        **common,
                    )
                    journal = self.journal_store.save(
                        replace(
                            journal,
                            status=WorkflowJournalStatus.ACTIVE,
                        )
                    )
                else:
                    journal = self.journal_store.update_step(
                        journal,
                        index,
                        status=WorkflowJournalStepStatus.FAILED,
                        output=self._json_safe(result.output),
                        **common,
                    )
                    journal = self.journal_store.finalize(
                        journal,
                        status=WorkflowJournalStatus.FAILED,
                    )

            if result.status == ToolStatus.PERMISSION_REQUIRED:
                if self.runtime.lifecycle.state == CoreState.ASK:
                    self.runtime.transition(CoreState.LISTEN)
                if journal is not None:
                    effective_plan = self._plan_from_journal(journal)
                    completed = self._completed_from_journal(journal)
                    steps = completed + [current_result]
                else:
                    effective_plan = replace(plan, steps=tuple(pending))
                    completed.append(current_result)
                    steps = completed
                return WorkflowResult(
                    status=WorkflowStatus.PERMISSION_REQUIRED,
                    goal=goal,
                    plan=effective_plan,
                    steps=tuple(steps),
                )

            if result.status != ToolStatus.COMPLETED:
                if self.runtime.lifecycle.state != CoreState.LISTEN:
                    if self.runtime.lifecycle.can_transition(CoreState.LISTEN):
                        self.runtime.transition(CoreState.LISTEN)
                if journal is not None:
                    effective_plan = self._plan_from_journal(journal)
                    completed = self._completed_from_journal(journal)
                    steps = completed + [current_result]
                else:
                    effective_plan = replace(plan, steps=tuple(pending))
                    completed.append(current_result)
                    steps = completed
                return WorkflowResult(
                    status=WorkflowStatus.FAILED,
                    goal=goal,
                    plan=effective_plan,
                    steps=tuple(steps),
                )

            if journal is not None:
                completed = self._completed_from_journal(journal)
                plan, journal = self._sync_journal_continuation(
                    self._plan_from_journal(journal),
                    journal,
                    completed,
                )
                pending = list(plan.steps)
            else:
                completed.append(current_result)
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

        effective_plan = (
            self._plan_from_journal(journal)
            if journal is not None
            else replace(plan, steps=tuple(pending))
        )
        if journal is not None:
            completed = self._completed_from_journal(journal)
        summary = self._synthesize(effective_plan, completed)
        final = self.memory_engine.create_record(
            domain="RESULTS",
            layer="operational",
            title=f"workflow:{effective_plan.intent.value}:completed",
            value={
                "goal": goal,
                "actor": actor,
                "workflow_id": effective_plan.id,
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

        if journal is not None:
            journal = self.journal_store.finalize(
                journal,
                status=WorkflowJournalStatus.COMPLETED,
                summary=summary,
                memory_record_id=final.id,
            )

        self.runtime.emit(
            EventType.MEMORY_RECORDED,
            payload={
                "record_id": final.id,
                "workflow_id": effective_plan.id,
                "domain": final.domain,
            },
            source="core-orchestrator",
        )
        self.runtime.emit(
            EventType.CYCLE_COMPLETED,
            payload={
                "route_id": effective_plan.id,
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
