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
from llm_router import ModelRouteProposal
from local_tools import build_default_registry
from memory_engine import MemoryEngine
from permissions import PermissionEngine
from router import BrainRouter, RouteIntent, RoutePlan
from runtime import CoreRuntime
from sqlite_adapter import SQLiteMemoryStorage


class StubBrain:
    def __init__(self, proposal: ModelRouteProposal) -> None:
        self.proposal = proposal
        self.calls = 0

    def propose(self, message: str, *, memory_context=()) -> ModelRouteProposal:
        self.calls += 1
        return self.proposal


def model_plan(tool_name: str) -> ModelRouteProposal:
    return ModelRouteProposal(
        raw_response='{"intent": "PROJECT_STATUS", "tool_name": "' + tool_name + '"}',
        plan=RoutePlan(
            intent=RouteIntent.PROJECT_STATUS,
            tool_name=tool_name,
            arguments={},
            reason="Model-backed route proposal, bounded by the tool registry",
        ),
        rejected_reason=None,
    )


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    runtime = CoreRuntime()
    observed = []
    runtime.events.subscribe_all(observed.append)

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

    def build_loop(brain) -> CoreLoop:
        return CoreLoop(
            runtime=runtime,
            router=BrainRouter(registry),
            executor=executor,
            memory_engine=MemoryEngine(),
            memory_storage=storage,
            llm_brain=brain,
        )

    deterministic = build_loop(StubBrain(model_plan("project.status")))
    result = deterministic.handle_message("Donne-moi l’état du projet WORLDai")
    assert result.status == LoopStatus.COMPLETED
    assert deterministic.llm_brain.calls == 0
    selected = [e for e in observed if e.type is EventType.ROUTE_SELECTED][-1]
    assert selected.payload["brain"] == "deterministic"
    print("DETERMINISTIC MATCH SKIPS THE MODEL: OK")

    fallback = build_loop(StubBrain(model_plan("project.status")))
    result = fallback.handle_message("Raconte-moi une histoire")
    assert result.status == LoopStatus.COMPLETED
    assert result.plan.tool_name == "project.status"
    assert fallback.llm_brain.calls == 1
    consulted = [e for e in observed if e.type is EventType.LLM_ROUTE_CONSULTED][-1]
    assert consulted.payload["used"] is True
    selected = [e for e in observed if e.type is EventType.ROUTE_SELECTED][-1]
    assert selected.payload["brain"] == "llm"
    assert runtime.lifecycle.state == CoreState.LISTEN
    print("LLM FALLBACK USED FOR UNSUPPORTED MESSAGE: OK")

    broken = build_loop(
        StubBrain(
            ModelRouteProposal(
                raw_response="",
                plan=None,
                rejected_reason="model response absent or not parseable JSON",
            )
        )
    )
    result = broken.handle_message("Raconte-moi une histoire")
    assert result.status == LoopStatus.UNSUPPORTED
    assert broken.llm_brain.calls == 1
    consulted = [e for e in observed if e.type is EventType.LLM_ROUTE_CONSULTED][-1]
    assert consulted.payload["used"] is False
    assert consulted.payload["rejected_reason"]
    assert runtime.lifecycle.state == CoreState.LISTEN
    print("MODEL FAILURE DEGRADES TO HONEST UNSUPPORTED: OK")

    storage.close()
    print("CORE LLM BRAIN WIRING: ALL TESTS PASSED")
