from __future__ import annotations

from dataclasses import asdict
from typing import Any

from events import EventType
from executor import ToolExecutionResult, ToolStatus
from lifecycle import CoreState
from memory_engine import MemoryEngine
from permissions import RiskLevel


class BridgeBusyError(RuntimeError):
    pass


class BridgeToolRejected(PermissionError):
    pass


class BridgeService:
    """
    Local transport adapter for trusted external agents.

    The bridge never changes a tool's registered risk. Direct RPC may reach
    registered Level 0-2 tools, but Level 2 still requires an exact signed
    authorization for this actor/scope. Level 3-4 remain bridge-blocked.
    Every accepted call still passes through ToolExecutor -> PermissionEngine
    -> verification -> audit.
    """

    def __init__(self, components, *, actor: str = "external:chatgpt") -> None:
        self.components = components
        self.actor = actor

    def health(self) -> dict[str, Any]:
        runtime = self.components.runtime
        return {
            "service": "CORE Bridge",
            "version": "0.1",
            "actor": self.actor,
            "runtime_running": runtime.running,
            "runtime_state": runtime.lifecycle.state.value,
        }

    def tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "risk": int(tool.risk),
                "affected_systems": list(tool.affected_systems),
                "bridge_direct": tool.risk <= RiskLevel.MODERATE_EXTERNAL,
            }
            for tool in self.components.registry.list()
        ]

    def message(self, text: str) -> dict[str, Any]:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("message must be a non-empty string")
        result = self.components.loop.handle_message(
            text,
            actor=self.actor,
            source="core-bridge",
        )
        permission = result.tool_result.permission if result.tool_result else None
        return {
            "status": result.status.value,
            "message": result.message,
            "intent": result.plan.intent.value,
            "tool": result.plan.tool_name,
            "route_id": result.plan.id,
            "memory_record_id": result.memory_record_id,
            "verification": result.tool_result.verification if result.tool_result else None,
            "result": result.tool_result.output if result.tool_result else None,
            "permission_decision": permission.decision.value if permission else None,
            "permission_reason": permission.reason if permission else None,
            "permission_risk": int(permission.risk) if permission else None,
            "permission_basis": permission.permission_basis if permission else None,
            "arguments": result.tool_result.arguments if result.tool_result else None,
        }

    def _remember_tool(self, result: ToolExecutionResult) -> str:
        domain = "RESULTS" if result.status == ToolStatus.COMPLETED else "FAILURES"
        record = self.components.memory_engine.create_record(
            domain=domain,
            layer="operational",
            title=f"bridge:{result.tool}:{result.status.value.lower()}",
            value={
                "actor": self.actor,
                "tool": result.tool,
                "status": result.status.value,
                "output": result.output,
                "verification": result.verification,
                "permission_decision": result.permission.decision.value,
                "permission_basis": result.permission.permission_basis,
            },
            source_type="tool",
            confidence=1.0,
            tags=("core-bridge", "external-agent", "verified-tool-result"),
        )
        self.components.memory_storage.save(record)
        self.components.runtime.emit(
            EventType.MEMORY_RECORDED,
            payload={
                "record_id": record.id,
                "domain": record.domain,
                "tool": result.tool,
                "actor": self.actor,
            },
            source="core-bridge",
        )
        return record.id

    def execute_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        definition = self.components.registry.get(name)
        if definition.risk > RiskLevel.MODERATE_EXTERNAL:
            raise BridgeToolRejected(
                "CORE Bridge direct RPC is limited to registered Level 0-2 tools; "
                "Level 2 still requires signed scope authorization"
            )

        runtime = self.components.runtime
        if not runtime.running:
            runtime.start()
        if runtime.lifecycle.state != CoreState.LISTEN:
            raise BridgeBusyError(
                f"CORE is busy; current state={runtime.lifecycle.state.value}"
            )

        runtime.transition(CoreState.THINK)
        runtime.transition(CoreState.PLAN)
        result = self.components.executor.execute(
            name,
            arguments=dict(arguments or {}),
            actor=self.actor,
            rememberer=self._remember_tool,
        )
        return {
            "tool": result.tool,
            "status": result.status.value,
            "permission": result.permission.decision.value,
            "permission_basis": result.permission.permission_basis,
            "verification": result.verification,
            "memory_record_id": result.memory_record_id,
            "result": result.output,
            "error": result.error,
        }
