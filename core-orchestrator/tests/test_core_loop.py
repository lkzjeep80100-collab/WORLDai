from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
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
from core_loop import CoreLoop, LoopStatus
from events import EventType
from executor import ToolExecutor
from lifecycle import CoreState
from local_tools import build_default_registry
from memory_engine import MemoryEngine
from permissions import PermissionEngine
from router import BrainRouter
from runtime import CoreRuntime
from sqlite_adapter import SQLiteMemoryStorage


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    runtime = CoreRuntime()
    observed = []
    runtime.events.subscribe_all(observed.append)

    authority = AuthorizationAuthority.open_or_create(tmp / "authority.key")
    authorization_store = SignedAuthorizationStore(
        tmp / "authorizations.jsonl", authority=authority
    )
    permissions = PermissionEngine(authorization_store)
    registry = build_default_registry(ROOT)
    audit = AuditLog(tmp / "audit.jsonl")
    storage_path = tmp / "core.db"
    storage = SQLiteMemoryStorage(storage_path)
    memory_engine = MemoryEngine()

    seed = memory_engine.create_record(
        domain="PROJECTS",
        layer="operational",
        title="WORLDai active project",
        value={"project": "WORLDai", "state": "active"},
        source_type="system",
        tags=("worldai",),
    )
    storage.save(seed)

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
        memory_engine=memory_engine,
        memory_storage=storage,
    )

    before = storage.count()
    result = loop.handle_message("Donne-moi l’état du projet WORLDai")

    assert result.status == LoopStatus.COMPLETED
    assert result.plan.tool_name == "project.status"
    assert result.plan.memory_records_considered >= 1
    assert result.tool_result is not None
    assert result.tool_result.output["project"] == "WORLDai"
    assert result.tool_result.output["all_expected_present"] is True
    assert result.tool_result.verification == "Expected WORLDai organs present"
    assert result.memory_record_id is not None
    assert runtime.lifecycle.state == CoreState.LISTEN
    assert storage.count() == before + 1

    remembered = storage.get(result.memory_record_id)
    assert remembered is not None
    assert remembered.domain == "RESULTS"
    assert remembered.value["message"] == "Donne-moi l’état du projet WORLDai"
    assert remembered.value["tool"] == "project.status"
    assert remembered.value["verification"] == "Expected WORLDai organs present"
    print("MESSAGE -> MEMORY -> ROUTER -> TOOL -> VERIFY -> REMEMBER: OK")

    event_types = [event.type for event in observed]
    required = [
        EventType.MESSAGE,
        EventType.ROUTE_SELECTED,
        EventType.TOOL_REQUESTED,
        EventType.TOOL_ALLOWED,
        EventType.TOOL_COMPLETED,
        EventType.MEMORY_RECORDED,
        EventType.CYCLE_COMPLETED,
    ]
    cursor = -1
    for event_type in required:
        cursor = event_types.index(event_type, cursor + 1)
    print("END-TO-END EVENT ORDER: OK")

    storage.close()
    reopened = SQLiteMemoryStorage(storage_path)
    persisted = reopened.get(result.memory_record_id)
    assert persisted is not None
    assert persisted.value["status"] == "COMPLETED"
    reopened.close()
    print("RESULT SURVIVES PROCESS RESTART: OK")

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    runtime = CoreRuntime()
    authority = AuthorizationAuthority.open_or_create(tmp / "authority.key")
    permissions = PermissionEngine(
        SignedAuthorizationStore(tmp / "authorizations.jsonl", authority=authority)
    )
    registry = build_default_registry(ROOT)
    storage = SQLiteMemoryStorage(tmp / "core.db")
    executor = ToolExecutor(
        registry=registry,
        permissions=permissions,
        runtime=runtime,
        audit=AuditLog(tmp / "audit.jsonl"),
    )
    loop = CoreLoop(
        runtime=runtime,
        router=BrainRouter(registry),
        executor=executor,
        memory_engine=MemoryEngine(),
        memory_storage=storage,
    )
    unsupported = loop.handle_message("Raconte-moi une histoire")
    assert unsupported.status == LoopStatus.UNSUPPORTED
    assert runtime.lifecycle.state == CoreState.LISTEN
    storage.close()
    print("UNSUPPORTED MESSAGE RETURNS SAFELY TO LISTEN: OK")

print("CORE END-TO-END LOOP: PASS")
