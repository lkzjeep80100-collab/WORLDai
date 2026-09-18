#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
for path in (
    ROOT / "core-orchestrator" / "src",
    ROOT / "core-router" / "src",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
    ROOT / "core-runtime" / "src",
    ROOT / "core-memory" / "src",
    ROOT / "core-memory" / "adapters",
):
    sys.path.insert(0, str(path))

from audit import AuditLog
from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from core_loop import CoreLoop
from executor import ToolExecutor
from local_tools import build_default_registry
from memory_engine import MemoryEngine
from permissions import PermissionEngine
from router import BrainRouter
from runtime import CoreRuntime
from sqlite_adapter import SQLiteMemoryStorage


def build_loop() -> tuple[CoreLoop, SQLiteMemoryStorage]:
    runtime = CoreRuntime()
    registry = build_default_registry(ROOT)

    authority = AuthorizationAuthority.open_or_create(
        ROOT / "core-permissions" / "state" / "founder.authority.key"
    )
    authorization_store = SignedAuthorizationStore(
        ROOT / "core-permissions" / "data" / "authorizations.jsonl",
        authority=authority,
    )
    permissions = PermissionEngine(authorization_store)
    audit = AuditLog(ROOT / "core-tools" / "data" / "audit.jsonl")
    storage = SQLiteMemoryStorage(ROOT / "core-memory" / "data" / "core-live.db")

    executor = ToolExecutor(
        registry=registry,
        permissions=permissions,
        runtime=runtime,
        audit=audit,
    )
    loop = CoreLoop(
        runtime=runtime,
        router=BrainRouter(registry),
        executor=executor,
        memory_engine=MemoryEngine(),
        memory_storage=storage,
    )
    return loop, storage


def main(argv: list[str]) -> int:
    message = " ".join(argv[1:]).strip()
    if not message:
        print('Usage: python core-orchestrator/cli.py "donne-moi l’état du projet WORLDai"')
        return 2

    loop, storage = build_loop()
    try:
        result = loop.handle_message(message)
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
        storage.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
