from __future__ import annotations

from typing import Any

from permissions import RiskLevel
from registry import ToolDefinition, ToolRegistry
from verification import VerificationResult


def register_workflow_tools(registry: ToolRegistry, journal_store) -> None:
    def workflow_list(args: dict[str, Any]) -> dict[str, Any]:
        if args:
            raise ValueError("workflows.list accepts no arguments")
        items = [
            journal_store.load(workflow_id).as_dict()
            for workflow_id in journal_store.list_ids()
        ]
        return {
            "command": "workflow-list",
            "count": len(items),
            "items": items,
        }

    def verify_list(args, result) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and result.get("command") == "workflow-list"
            and isinstance(result.get("items"), list)
        )
        return VerificationResult(
            ok=ok,
            detail="Durable CORE workflows listed" if ok else "Workflow list failed",
        )

    registry.register(ToolDefinition(
        name="workflows.list",
        description="List persisted durable multi-step workflow journals.",
        risk=RiskLevel.OBSERVATION,
        affected_systems=("CORE", "workflow-journal"),
        handler=workflow_list,
        verifier=verify_list,
        parallel_safe=True,
    ))

    def workflow_inspect(args: dict[str, Any]) -> dict[str, Any]:
        if set(args) != {"workflow_id"}:
            raise ValueError("workflows.inspect requires exactly workflow_id")
        workflow_id = args["workflow_id"]
        if not isinstance(workflow_id, str) or not workflow_id.strip():
            raise ValueError("workflow_id must be a non-empty string")
        item = journal_store.load(workflow_id.strip()).as_dict()
        return {
            "command": "workflow-inspect",
            "workflow_id": workflow_id.strip(),
            "item": item,
        }

    def verify_inspect(args, result) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and result.get("command") == "workflow-inspect"
            and result.get("workflow_id") == args.get("workflow_id")
            and isinstance(result.get("item"), dict)
        )
        return VerificationResult(
            ok=ok,
            detail=(
                "Durable CORE workflow inspected"
                if ok else "Workflow inspection failed"
            ),
        )

    registry.register(ToolDefinition(
        name="workflows.inspect",
        description="Inspect one persisted durable multi-step workflow journal.",
        risk=RiskLevel.OBSERVATION,
        affected_systems=("CORE", "workflow-journal"),
        handler=workflow_inspect,
        verifier=verify_inspect,
    ))
