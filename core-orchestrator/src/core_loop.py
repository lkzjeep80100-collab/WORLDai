from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any
import json

from events import EventType
from executor import ToolExecutionResult, ToolExecutor, ToolStatus
from lifecycle import CoreState
from memory_engine import MemoryEngine
from router import BrainRouter, RouteIntent, RoutePlan
from runtime import CoreRuntime
from storage import MemoryStorage


class LoopStatus(str, Enum):
    COMPLETED = "COMPLETED"
    PERMISSION_REQUIRED = "PERMISSION_REQUIRED"
    DENIED = "DENIED"
    FAILED = "FAILED"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass(frozen=True)
class CoreLoopResult:
    status: LoopStatus
    message: str
    plan: RoutePlan
    tool_result: ToolExecutionResult | None = None
    memory_record_id: str | None = None


class CoreLoop:
    """
    Composition root for CORE's first real end-to-end cycle.

    MESSAGE -> MEMORY CONTEXT -> THINK -> ROUTE/PLAN -> PERMISSION -> TOOL ->
    VERIFY -> REMEMBER -> LISTEN
    """

    def __init__(
        self,
        *,
        runtime: CoreRuntime,
        router: BrainRouter,
        executor: ToolExecutor,
        memory_engine: MemoryEngine,
        memory_storage: MemoryStorage,
        memory_context_limit: int = 20,
        llm_brain: Any | None = None,
    ) -> None:
        if memory_context_limit < 1:
            raise ValueError("memory_context_limit must be >= 1")
        self.runtime = runtime
        self.router = router
        self.executor = executor
        self.memory_engine = memory_engine
        self.memory_storage = memory_storage
        self.memory_context_limit = memory_context_limit
        self.llm_brain = llm_brain

    def _context(self):
        return self.memory_storage.search(status="current", limit=self.memory_context_limit)

    @staticmethod
    def _json_safe(value: Any) -> Any:
        # Persistence must never accidentally serialize executable objects.
        return json.loads(json.dumps(value, ensure_ascii=False, default=repr))

    def _rememberer(self, message: str, plan: RoutePlan, actor: str):
        def remember(result: ToolExecutionResult) -> str:
            domain = "RESULTS" if result.status == ToolStatus.COMPLETED else "FAILURES"
            record = self.memory_engine.create_record(
                domain=domain,
                layer="operational",
                title=f"{result.tool}: {result.status.value.lower()}",
                value={
                    "message": message,
                    "actor": actor,
                    "route_id": plan.id,
                    "intent": plan.intent.value,
                    "tool": result.tool,
                    "status": result.status.value,
                    "output": self._json_safe(result.output),
                    "verification": result.verification,
                    "permission_decision": result.permission.decision.value,
                    "permission_basis": result.permission.permission_basis,
                },
                source_type="tool",
                confidence=1.0,
                tags=("core-loop", "verified-tool-result"),
            )
            self.memory_storage.save(record)
            self.runtime.emit(
                EventType.MEMORY_RECORDED,
                payload={
                    "record_id": record.id,
                    "domain": record.domain,
                    "route_id": plan.id,
                    "tool": result.tool,
                },
                source="core-orchestrator",
            )
            return record.id

        return remember

    def handle_message(
        self,
        message: str,
        *,
        actor: str = "CORE",
        source: str = "user",
    ) -> CoreLoopResult:
        if not isinstance(message, str) or not message.strip():
            raise ValueError("message must be a non-empty string")
        if not self.runtime.running:
            self.runtime.start()
        if self.runtime.lifecycle.state != CoreState.LISTEN:
            raise RuntimeError(
                "CORE must be in LISTEN before a new message; "
                f"current={self.runtime.lifecycle.state.value}"
            )

        self.runtime.emit(
            EventType.MESSAGE,
            payload={"text": message, "actor": actor},
            source=source,
        )
        self.runtime.transition(CoreState.THINK)

        memory_context = self._context()
        plan = self.router.route(message, memory_context=memory_context)
        brain = "deterministic"
        if plan.intent is RouteIntent.UNSUPPORTED and self.llm_brain is not None:
            proposal = self.llm_brain.propose(message, memory_context=memory_context)
            self.runtime.emit(
                EventType.LLM_ROUTE_CONSULTED,
                payload={
                    "used": proposal.plan is not None,
                    "rejected_reason": proposal.rejected_reason,
                },
                source="core-router",
            )
            if proposal.plan is not None:
                plan = proposal.plan
                brain = "llm"
        self.runtime.emit(
            EventType.ROUTE_SELECTED,
            payload={
                "route_id": plan.id,
                "intent": plan.intent.value,
                "tool": plan.tool_name,
                "reason": plan.reason,
                "memory_records_considered": plan.memory_records_considered,
                "brain": brain,
            },
            source="core-router",
        )

        if not plan.executable:
            self.runtime.emit(
                EventType.ROUTE_UNSUPPORTED,
                payload={"route_id": plan.id, "reason": plan.reason},
                source="core-router",
            )
            self.runtime.transition(CoreState.LISTEN)
            return CoreLoopResult(
                status=LoopStatus.UNSUPPORTED,
                message=message,
                plan=plan,
            )

        self.runtime.transition(CoreState.PLAN)
        tool_result = self.executor.execute(
            plan.tool_name,
            arguments=plan.arguments,
            actor=actor,
            rememberer=self._rememberer(message, plan, actor),
        )

        status_map = {
            ToolStatus.COMPLETED: LoopStatus.COMPLETED,
            ToolStatus.PERMISSION_REQUIRED: LoopStatus.PERMISSION_REQUIRED,
            ToolStatus.DENIED: LoopStatus.DENIED,
            ToolStatus.FAILED: LoopStatus.FAILED,
        }
        loop_status = status_map[tool_result.status]

        # A permission pause intentionally remains in ASK and is not a completed cycle.
        if tool_result.status == ToolStatus.COMPLETED:
            if self.runtime.lifecycle.state != CoreState.LISTEN:
                raise RuntimeError("completed tool cycle did not return CORE to LISTEN")
            self.runtime.emit(
                EventType.CYCLE_COMPLETED,
                payload={
                    "route_id": plan.id,
                    "tool": tool_result.tool,
                    "memory_record_id": tool_result.memory_record_id,
                },
                source="core-orchestrator",
            )

        return CoreLoopResult(
            status=loop_status,
            message=message,
            plan=plan,
            tool_result=tool_result,
            memory_record_id=tool_result.memory_record_id,
        )
