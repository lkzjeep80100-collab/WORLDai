#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
for path in (
    ROOT / "core-android" / "src",
    ROOT / "core-orchestrator" / "src",
    ROOT / "core-router" / "src",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
    ROOT / "core-runtime" / "src",
    ROOT / "core-memory" / "src",
    ROOT / "core-memory" / "adapters",
):
    sys.path.insert(0, str(path))

from bootstrap import build_components


def main(argv: list[str]) -> int:
    args = list(argv[1:])
    workflow_id = None
    if len(args) >= 2 and args[0] == "--workflow-id":
        workflow_id = args[1].strip()
        args = args[2:]
        if not workflow_id:
            print("--workflow-id requires a non-empty value")
            return 2

    goal = " ".join(args).strip()
    if not goal:
        print(
            'Usage: python core-orchestrator/workflow_cli.py '
            '[--workflow-id ID] "workflow goal"'
        )
        return 2

    components = build_components(ROOT)
    try:
        result = components.workflow.handle_goal(
            goal,
            workflow_id=workflow_id,
        )
        output = {
            "status": result.status.value,
            "intent": result.plan.intent.value,
            "workflow_id": result.plan.id,
            "memory_records_considered": (
                result.plan.memory_records_considered
            ),
            "steps": [
                {
                    "index": item.index,
                    "purpose": item.purpose,
                    "tool": item.tool_result.tool,
                    "status": item.tool_result.status.value,
                    "verification": item.tool_result.verification,
                    "memory_record_id": (
                        item.tool_result.memory_record_id
                    ),
                }
                for item in result.steps
            ],
            "memory_record_id": result.memory_record_id,
            "summary": result.summary,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return (
            0
            if result.status.value in {"COMPLETED", "UNSUPPORTED"}
            else 1
        )
    finally:
        components.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
