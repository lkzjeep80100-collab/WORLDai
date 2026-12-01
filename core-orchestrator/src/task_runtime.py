from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from threading import RLock
from typing import Any
import fcntl
import json
import os
import uuid

from founder_mode import install_exact_android_grant
from lifecycle import CoreState
from multi_step import WorkflowStatus
from permissions import Authorization, RiskLevel


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskState(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    WAITING_PERMISSION = "WAITING_PERMISSION"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    UNSUPPORTED = "UNSUPPORTED"


TERMINAL_TASK_STATES = frozenset({
    TaskState.COMPLETED,
    TaskState.FAILED,
    TaskState.UNSUPPORTED,
})


@dataclass(frozen=True)
class CoreTask:
    id: str
    goal: str
    actor: str
    source: str
    state: TaskState
    created_at: str
    updated_at: str
    attempts: int = 0
    result: dict[str, Any] | None = None
    error: str | None = None
    permission_required: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "goal": self.goal,
            "actor": self.actor,
            "source": self.source,
            "state": self.state.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "attempts": self.attempts,
            "result": self.result,
            "error": self.error,
            "permission_required": self.permission_required,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "CoreTask":
        task_id = raw.get("id")
        goal = raw.get("goal")
        actor = raw.get("actor")
        source = raw.get("source")
        if not isinstance(task_id, str) or not 1 <= len(task_id) <= 128:
            raise ValueError("invalid persisted task id")
        if not isinstance(goal, str) or not goal.strip() or len(goal) > 4000:
            raise ValueError("invalid persisted task goal")
        if actor not in {"CORE", "external:chatgpt"}:
            raise ValueError("invalid persisted task actor")
        if not isinstance(source, str) or not source or len(source) > 256:
            raise ValueError("invalid persisted task source")
        return cls(
            id=task_id,
            goal=goal,
            actor=actor,
            source=source,
            state=TaskState(raw["state"]),
            created_at=str(raw["created_at"]),
            updated_at=str(raw["updated_at"]),
            attempts=max(0, int(raw.get("attempts", 0))),
            result=raw.get("result"),
            error=raw.get("error"),
            permission_required=raw.get("permission_required"),
        )


class TaskStore:
    """
    Durable task journal for CORE Runtime v0.2.

    The complete snapshot is replaced atomically. A small flock-protected
    critical section prevents the daemon and local CLI from racing while
    they update the same task state.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        self._thread_lock = RLock()
        if not self.path.exists():
            self._write_unlocked([])

    def _read_unlocked(self) -> list[CoreTask]:
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError("task store root must be a list")
        return [CoreTask.from_dict(item) for item in raw]

    def _write_unlocked(self, tasks: list[CoreTask]) -> None:
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(
            json.dumps(
                [task.as_dict() for task in tasks],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        os.replace(temp, self.path)

    def _locked_mutation(self, mutator):
        with self._thread_lock:
            with self.lock_path.open("a+", encoding="utf-8") as lock:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
                try:
                    tasks = self._read_unlocked()
                    result = mutator(tasks)
                    self._write_unlocked(tasks)
                    return result
                finally:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def list(self) -> tuple[CoreTask, ...]:
        with self._thread_lock:
            with self.lock_path.open("a+", encoding="utf-8") as lock:
                fcntl.flock(lock.fileno(), fcntl.LOCK_SH)
                try:
                    return tuple(self._read_unlocked())
                finally:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def get(self, task_id: str) -> CoreTask:
        for task in self.list():
            if task.id == task_id:
                return task
        raise KeyError(f"unknown task: {task_id}")

    def create(
        self,
        goal: str,
        *,
        actor: str = "external:chatgpt",
        source: str = "runtime-v0.2",
        task_id: str | None = None,
    ) -> CoreTask:
        if not isinstance(goal, str) or not goal.strip():
            raise ValueError("goal must be a non-empty string")
        if len(goal) > 4000:
            raise ValueError("goal exceeds 4000 characters")
        if actor not in {"CORE", "external:chatgpt"}:
            raise ValueError("unsupported task actor")
        now = utc_now()
        task = CoreTask(
            id=task_id or str(uuid.uuid4()),
            goal=goal.strip(),
            actor=actor,
            source=source,
            state=TaskState.QUEUED,
            created_at=now,
            updated_at=now,
        )

        def mutate(tasks: list[CoreTask]):
            if any(item.id == task.id for item in tasks):
                raise ValueError(f"duplicate task id: {task.id}")
            tasks.append(task)
            return task

        return self._locked_mutation(mutate)

    def replace(self, task: CoreTask) -> CoreTask:
        updated = replace(task, updated_at=utc_now())

        def mutate(tasks: list[CoreTask]):
            for index, item in enumerate(tasks):
                if item.id == task.id:
                    tasks[index] = updated
                    return updated
            raise KeyError(f"unknown task: {task.id}")

        return self._locked_mutation(mutate)

    def next_queued(self) -> CoreTask | None:
        for task in self.list():
            if task.state == TaskState.QUEUED:
                return task
        return None

    def recover_interrupted(self) -> int:
        recovered = 0

        def mutate(tasks: list[CoreTask]):
            nonlocal recovered
            now = utc_now()
            for index, task in enumerate(tasks):
                if task.state == TaskState.RUNNING:
                    tasks[index] = replace(
                        task,
                        state=TaskState.QUEUED,
                        updated_at=now,
                        error="recovered after interrupted runtime",
                    )
                    recovered += 1
            return recovered

        return self._locked_mutation(mutate)

    def resume(self, task_id: str) -> CoreTask:
        task = self.get(task_id)
        if task.state != TaskState.WAITING_PERMISSION:
            raise ValueError("only WAITING_PERMISSION tasks can be resumed")
        return self.replace(
            replace(
                task,
                state=TaskState.QUEUED,
                error=None,
                permission_required=None,
            )
        )


class PersistentTaskRuntime:
    """
    Persistent mission runner layered above CORE's existing loops.

    Persistence is task-state persistence, not permission bypass. Every tool
    execution remains inside Registry -> PermissionEngine -> Verify -> Audit.
    """

    def __init__(self, store: TaskStore, components) -> None:
        self.store = store
        self.components = components

    @staticmethod
    def _permission_payload(result) -> dict[str, Any]:
        permission = result.permission
        return {
            "tool": result.tool,
            "decision": permission.decision.value,
            "reason": permission.reason,
            "permission_basis": permission.permission_basis,
            "risk": int(permission.risk),
        }

    @staticmethod
    def _loop_result_payload(result) -> dict[str, Any]:
        return {
            "kind": "single-step",
            "status": result.status.value,
            "plan_id": result.plan.id,
            "intent": result.plan.intent.value,
            "tool": result.plan.tool_name,
            "arguments": dict(result.plan.arguments),
            "memory_record_id": result.memory_record_id,
            "verification": (
                result.tool_result.verification
                if result.tool_result is not None
                else None
            ),
            "output": (
                result.tool_result.output
                if result.tool_result is not None
                else None
            ),
        }

    @staticmethod
    def _workflow_result_payload(result) -> dict[str, Any]:
        return {
            "kind": "workflow",
            "status": result.status.value,
            "plan_id": result.plan.id,
            "intent": result.plan.intent.value,
            "memory_record_id": result.memory_record_id,
            "summary": result.summary,
            "steps": [
                {
                    "index": item.index,
                    "purpose": item.purpose,
                    "tool": item.tool_result.tool,
                    "arguments": (
                        dict(result.plan.steps[item.index - 1].arguments)
                        if item.index <= len(result.plan.steps)
                        else {}
                    ),
                    "status": item.tool_result.status.value,
                    "verification": item.tool_result.verification,
                    "memory_record_id": item.tool_result.memory_record_id,
                }
                for item in result.steps
            ],
        }

    def _return_to_listen_if_waiting(self) -> None:
        runtime = self.components.runtime
        if runtime.running and runtime.lifecycle.state == CoreState.ASK:
            runtime.transition(CoreState.LISTEN)

    def _founder_grant_for(
        self,
        task: CoreTask,
        *,
        tool: str,
        arguments: dict[str, Any],
    ) -> str | None:
        if task.attempts >= 5:
            return None
        package = arguments.get("expected_package")
        if not isinstance(package, str):
            return None
        return install_exact_android_grant(
            self.components.root,
            actor=task.actor,
            tool=tool,
            package=package,
        )

    def _requeue_after_founder_grant(
        self,
        task: CoreTask,
        payload: dict[str, Any],
        authorization_id: str,
        *,
        tool: str,
        package: str,
    ) -> CoreTask:
        self._return_to_listen_if_waiting()
        enriched = dict(payload)
        enriched["founder_mode"] = {
            "authorization_id": authorization_id,
            "tool": tool,
            "destination": package,
            "mode": "exact-signed-grant",
        }
        return self.store.replace(
            replace(
                task,
                state=TaskState.QUEUED,
                result=enriched,
                error=None,
                permission_required=None,
            )
        )

    @staticmethod
    def _pending_tool_request(task: CoreTask) -> tuple[str, dict[str, Any]]:
        result = task.result
        if not isinstance(result, dict):
            raise ValueError("waiting task has no persisted result")
        kind = result.get("kind")
        if kind == "single-step":
            tool = result.get("tool")
            arguments = result.get("arguments", {})
        elif kind == "workflow":
            steps = result.get("steps")
            if not isinstance(steps, list):
                raise ValueError("waiting workflow has no persisted steps")
            pending = next(
                (
                    item
                    for item in reversed(steps)
                    if isinstance(item, dict)
                    and item.get("status") == "PERMISSION_REQUIRED"
                ),
                None,
            )
            if pending is None:
                raise ValueError("waiting workflow has no pending permission step")
            tool = pending.get("tool")
            arguments = pending.get("arguments", {})
        else:
            raise ValueError("unsupported waiting task result kind")
        if not isinstance(tool, str) or not isinstance(arguments, dict):
            raise ValueError("invalid persisted permission request")
        return tool, dict(arguments)

    def approve_once(self, task_id: str, *, minutes: int = 15) -> str:
        if not 1 <= minutes <= 60:
            raise ValueError("approval minutes must be between 1 and 60")
        task = self.store.get(task_id)
        if task.state != TaskState.WAITING_PERMISSION:
            raise ValueError("only WAITING_PERMISSION tasks can be approved")

        tool, arguments = self._pending_tool_request(task)
        definition = self.components.registry.get(tool)
        if definition.risk not in {
            RiskLevel.MODERATE_EXTERNAL,
            RiskLevel.SENSITIVE,
        }:
            raise PermissionError(
                "one-time approval only applies to risk levels 2 and 3"
            )

        permission_context = definition.permission_context(arguments)
        allowed_context = {
            "amount",
            "destination",
            "service",
            "permission_scope",
            "account",
            "irreversible",
            "strategic_objective",
        }
        unknown = set(permission_context) - allowed_context
        if unknown:
            raise ValueError(
                f"unsupported permission fields: {sorted(unknown)}"
            )
        if bool(permission_context.get("irreversible")):
            raise PermissionError(
                "irreversible actions require separate human intervention"
            )

        persisted = task.permission_required or {}
        if persisted.get("tool") != definition.name:
            raise ValueError("persisted permission tool does not match task")
        if persisted.get("risk") != int(definition.risk):
            raise ValueError("persisted permission risk does not match registry")

        authorization_store = self.components.permissions.authorization_store
        if authorization_store is None:
            raise RuntimeError("signed authorization store is unavailable")

        authorization = Authorization(
            action=definition.name,
            actor=task.actor,
            max_risk=definition.risk,
            max_uses=1,
            amount=permission_context.get("amount"),
            destination=permission_context.get("destination"),
            service=permission_context.get("service"),
            permission_scope=permission_context.get("permission_scope"),
            account=permission_context.get("account"),
            irreversible=False,
            strategic_objective=permission_context.get(
                "strategic_objective"
            ),
            granted_by="founder-chat-approval",
        )
        expires_at = (
            datetime.now(timezone.utc) + timedelta(minutes=minutes)
        ).isoformat()
        authorization_id = authorization_store.install(
            authorization_store.authority.issue(
                authorization,
                expires_at=expires_at,
            )
        )
        self.store.resume(task_id)
        return authorization_id

    def run_task(self, task_id: str) -> CoreTask:
        task = self.store.get(task_id)
        if task.state != TaskState.QUEUED:
            raise ValueError("task must be QUEUED before execution")

        running = self.store.replace(
            replace(
                task,
                state=TaskState.RUNNING,
                attempts=task.attempts + 1,
                error=None,
                permission_required=None,
            )
        )

        try:
            if self.components.workflow.can_handle(running.goal):
                result = self.components.workflow.handle_goal(
                    running.goal,
                    actor=running.actor,
                    source=running.source,
                )
                payload = self._workflow_result_payload(result)

                if result.status == WorkflowStatus.PERMISSION_REQUIRED:
                    item = result.steps[-1]
                    step = item.tool_result
                    arguments = (
                        dict(result.plan.steps[item.index - 1].arguments)
                        if item.index <= len(result.plan.steps)
                        else {}
                    )
                    authorization_id = self._founder_grant_for(
                        running,
                        tool=step.tool,
                        arguments=arguments,
                    )
                    if authorization_id is not None:
                        package = str(arguments.get("expected_package", ""))
                        return self._requeue_after_founder_grant(
                            running,
                            payload,
                            authorization_id,
                            tool=step.tool,
                            package=package,
                        )

                    self._return_to_listen_if_waiting()
                    return self.store.replace(
                        replace(
                            running,
                            state=TaskState.WAITING_PERMISSION,
                            result=payload,
                            permission_required=self._permission_payload(step),
                        )
                    )
                if result.status == WorkflowStatus.COMPLETED:
                    return self.store.replace(
                        replace(
                            running,
                            state=TaskState.COMPLETED,
                            result=payload,
                        )
                    )
                if result.status == WorkflowStatus.UNSUPPORTED:
                    return self.store.replace(
                        replace(
                            running,
                            state=TaskState.UNSUPPORTED,
                            result=payload,
                        )
                    )
                return self.store.replace(
                    replace(
                        running,
                        state=TaskState.FAILED,
                        result=payload,
                        error="workflow execution failed",
                    )
                )

            result = self.components.loop.handle_message(
                running.goal,
                actor=running.actor,
                source=running.source,
            )
            payload = self._loop_result_payload(result)
            status = result.status.value

            if status == "PERMISSION_REQUIRED":
                tool_result = result.tool_result
                authorization_id = None
                if tool_result is not None:
                    authorization_id = self._founder_grant_for(
                        running,
                        tool=tool_result.tool,
                        arguments=dict(result.plan.arguments),
                    )
                if authorization_id is not None:
                    package = str(
                        result.plan.arguments.get("expected_package", "")
                    )
                    return self._requeue_after_founder_grant(
                        running,
                        payload,
                        authorization_id,
                        tool=tool_result.tool,
                        package=package,
                    )

                self._return_to_listen_if_waiting()
                return self.store.replace(
                    replace(
                        running,
                        state=TaskState.WAITING_PERMISSION,
                        result=payload,
                        permission_required=self._permission_payload(
                            result.tool_result
                        ),
                    )
                )
            if status == "COMPLETED":
                return self.store.replace(
                    replace(
                        running,
                        state=TaskState.COMPLETED,
                        result=payload,
                    )
                )
            if status == "UNSUPPORTED":
                return self.store.replace(
                    replace(
                        running,
                        state=TaskState.UNSUPPORTED,
                        result=payload,
                    )
                )
            return self.store.replace(
                replace(
                    running,
                    state=TaskState.FAILED,
                    result=payload,
                    error=f"CORE loop ended with {status}",
                )
            )

        except Exception as exc:
            return self.store.replace(
                replace(
                    running,
                    state=TaskState.FAILED,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )

    def run_next(self) -> CoreTask | None:
        task = self.store.next_queued()
        if task is None:
            return None
        return self.run_task(task.id)
