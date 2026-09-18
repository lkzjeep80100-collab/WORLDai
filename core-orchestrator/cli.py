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
    message = " ".join(argv[1:]).strip()
    if not message:
        print('Usage: python core-orchestrator/cli.py "donne-moi l’état du projet WORLDai"')
        return 2

    components = build_components(ROOT)
    try:
        result = components.loop.handle_message(message)
        output = {
            "status": result.status.value,
            "intent": result.plan.intent.value,
            "tool": result.plan.tool_name,
            "route_id": result.plan.id,
            "memory_records_considered": result.plan.memory_records_considered,
            "memory_record_id": result.memory_record_id,
            "verification": result.tool_result.verification if result.tool_result else None,
            "result": result.tool_result.output if result.tool_result else None,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0 if result.status.value in {"COMPLETED", "UNSUPPORTED"} else 1
    finally:
        components.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
