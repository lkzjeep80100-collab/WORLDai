from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Callable

from audit import AuditLog, AuditRecord
from events import EventType
from lifecycle import CoreState
from permissions import ActionRequest, PermissionDecision, PermissionEngine, PermissionResult
from registry import ToolRegistry
from runtime import CoreRuntime


class ToolStatus(str, Enum):
    COMPLETED = "COMPLETED"
    PERMISSION_REQUIRED = "PERMISSION_REQUIRED"
    DENIED = "DENIED"
    FAILED = "FAILED"


class ToolExecutionStateError(RuntimeError):
    pass


Rememberer = Callable[["ToolExecutionResult"], str | None]


@dataclass(frozen=True)
class ToolExecutionResult:
    tool: str
    status: ToolStatus
    permission: PermissionResult
    output: Any = None
    verification: str = "not-run"
    error: str | None = None
    memory_record_id: str | None = None
    arguments: dict[str, Any] | None = None


class ToolExecutor:
    """
    Controlled execution path:

    registry -> permission -> execute -> verify -> audit -> runtime event.
    """

    def __init__(
        self,
        *,
        registry: ToolRegistry,
        permissions: PermissionEngine,
        runtime: CoreRuntime,
        audit: AuditLog,
    ) -> None:
        self.registry = registry
        self.permissions = permissions
        self.runtime = runtime
        self.audit = audit

    def _emit(self, event_type: EventType, payload: dict[str, Any]) -> None:
        self.runtime.emit(event_type, payload=payload, source="core-tools")

    def _finish_cycle(
        self,
        result: ToolExecutionResult,
        rememberer: Rememberer | None,
    ) -> ToolExecutionResult:
        if self.runtime.lifecycle.state == CoreState.VERIFY:
            self.runtime.transition(CoreState.REMEMBER)

        memory_record_id = None
        if self.runtime.lifecycle.state == CoreState.REMEMBER:
            try:
                if rememberer is not None:
                    memory_record_id = rememberer(result)
            finally:
                # Even if persistence fails, do not strand the lifecycle in REMEMBER.
                self.runtime.transition(CoreState.LISTEN)

        if memory_record_id is not None:
            return replace(result, memory_record_id=memory_record_id)
        return result

    def execute(
        self,
        tool_name: str,
        *,
        arguments: dict[str, Any] | None = None,
        actor: str = "CORE",
        rememberer: Rememberer | None = None,
    ) -> ToolExecutionResult:
        if not self.runtime.running:
            raise ToolExecutionStateError("CORE runtime must be running before tool execution")
        if self.runtime.lifecycle.state not in {CoreState.PLAN, CoreState.ASK}:
            raise ToolExecutionStateError(
                "Tool execution requires CORE lifecycle state PLAN or ASK; "
                f"current={self.runtime.lifecycle.state.value}"
            )

        definition = self.registry.get(tool_name)
        arguments = dict(arguments or {})

        # Risk, affected systems and material permission fields come from
        # the registered definition. Caller arguments are interpreted only
        # through that definition's permission_context builder.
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
        unknown_context = set(permission_context) - allowed_context
        if unknown_context:
            raise ValueError(
                f"Tool {definition.name} produced unsupported permission fields: "
                f"{sorted(unknown_context)}"
            )

        request = ActionRequest(
            action=definition.name,
            risk=definition.risk,
            actor=actor,
            affected_systems=definition.affected_systems,
            metadata={"argument_keys": sorted(arguments)},
            **permission_context,
        )

        self._emit(
            EventType.TOOL_REQUESTED,
            {"tool": definition.name, "request_id": request.id, "risk": int(definition.risk)},
        )

        permission = self.permissions.evaluate(request)
        if (
            permission.decision == PermissionDecision.ALLOW
            and permission.permission_basis
            not in {None, "canonical-low-risk-default"}
        ):
            if not self.permissions.consume_authorization(
                permission.permission_basis
            ):
                permission = self.permissions.evaluate(request)

        if permission.decision == PermissionDecision.ASK:
            if self.runtime.lifecycle.state == CoreState.PLAN:
                self.runtime.transition(CoreState.ASK)
            self._emit(
                EventType.TOOL_PERMISSION_REQUIRED,
                {"tool": definition.name, "request_id": request.id, "reason": permission.reason},
            )
            self.audit.append(
                AuditRecord(
                    action=definition.name,
                    reason=permission.reason,
                    permission_basis=permission.permission_basis,
                    result="permission_required",
                    verification="not-run",
                    affected_systems=definition.affected_systems,
                )
            )
            return ToolExecutionResult(
                tool=definition.name,
                status=ToolStatus.PERMISSION_REQUIRED,
                permission=permission,
                arguments=dict(arguments),
            )

        if permission.decision == PermissionDecision.DENY:
            self.audit.append(
                AuditRecord(
                    action=definition.name,
                    reason=permission.reason,
                    permission_basis=permission.permission_basis,
                    result="denied",
                    verification="not-run",
                    affected_systems=definition.affected_systems,
                )
            )
            return ToolExecutionResult(
                tool=definition.name,
                status=ToolStatus.DENIED,
                permission=permission,
            )

        self._emit(
            EventType.TOOL_ALLOWED,
            {"tool": definition.name, "request_id": request.id, "permission_basis": permission.permission_basis},
        )
        self.runtime.transition(CoreState.ACT)

        try:
            output = definition.handler(arguments)
        except Exception as exc:
            self.runtime.transition(CoreState.VERIFY)
            verification = f"execution failed: {type(exc).__name__}: {exc}"
            self.audit.append(
                AuditRecord(
                    action=definition.name,
                    reason=permission.reason,
                    permission_basis=permission.permission_basis,
                    result="failed",
                    verification=verification,
                    affected_systems=definition.affected_systems,
                )
            )
            self._emit(
                EventType.TOOL_FAILED,
                {"tool": definition.name, "request_id": request.id, "error": str(exc)},
            )
            result = ToolExecutionResult(
                tool=definition.name,
                status=ToolStatus.FAILED,
                permission=permission,
                verification=verification,
                error=str(exc),
            )
            return self._finish_cycle(result, rememberer)

        self.runtime.transition(CoreState.VERIFY)
        verification_result = definition.verifier(arguments, output)

        if not verification_result.ok:
            self.audit.append(
                AuditRecord(
                    action=definition.name,
                    reason=permission.reason,
                    permission_basis=permission.permission_basis,
                    result="failed_verification",
                    verification=verification_result.detail,
                    affected_systems=definition.affected_systems,
                )
            )
            self._emit(
                EventType.TOOL_FAILED,
                {
                    "tool": definition.name,
                    "request_id": request.id,
                    "error": "verification_failed",
                    "verification": verification_result.detail,
                },
            )
            result = ToolExecutionResult(
                tool=definition.name,
                status=ToolStatus.FAILED,
                permission=permission,
                output=output,
                verification=verification_result.detail,
                error="verification_failed",
            )
            return self._finish_cycle(result, rememberer)

        self.audit.append(
            AuditRecord(
                action=definition.name,
                reason=permission.reason,
                permission_basis=permission.permission_basis,
                result="success",
                verification=verification_result.detail,
                affected_systems=definition.affected_systems,
            )
        )
        self._emit(
            EventType.TOOL_COMPLETED,
            {
                "tool": definition.name,
                "request_id": request.id,
                "verification": verification_result.detail,
            },
        )
        result = ToolExecutionResult(
            tool=definition.name,
            status=ToolStatus.COMPLETED,
            permission=permission,
            output=output,
            verification=verification_result.detail,
        )
        return self._finish_cycle(result, rememberer)
