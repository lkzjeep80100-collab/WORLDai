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
from events import EventType
from executor import ToolExecutor
from llm_router import ModelWorkflowProposal, OllamaWorkflowPlanner
from local_tools import build_default_registry
from memory_engine import MemoryEngine
from multi_step import MultiStepLoop, WorkflowStatus
from permissions import PermissionEngine
from planner import MultiStepPlanner, WorkflowIntent, WorkflowPlan, WorkflowStep
from runtime import CoreRuntime
from sqlite_adapter import SQLiteMemoryStorage


class StubPlanner:
    def __init__(self, proposal: ModelWorkflowProposal) -> None:
        self.proposal = proposal
        self.calls = 0

    def can_handle(self, goal: str) -> bool:
        return True

    def propose(self, goal: str, *, memory_context=()) -> ModelWorkflowProposal:
        self.calls += 1
        return self.proposal


def model_plan(steps) -> ModelWorkflowProposal:
    return ModelWorkflowProposal(
        raw_response='{"steps": []}',
        plan=WorkflowPlan(
            intent=WorkflowIntent.LLM_GOAL,
            steps=tuple(steps),
            reason="Model-backed multi-step proposal, bounded by the tool registry",
        ),
        rejected_reason=None,
    )


def observation_plan() -> ModelWorkflowProposal:
    return model_plan(
        (
            WorkflowStep(
                tool_name="project.status",
                arguments={},
                purpose="Inspect project organs",
            ),
            WorkflowStep(
                tool_name="file.read",
                arguments={"path": "docs/CORE_STATE.md"},
                purpose="Read operational state",
            ),
        )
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

    def build_workflow(brain) -> MultiStepLoop:
        return MultiStepLoop(
            runtime=runtime,
            planner=MultiStepPlanner(registry),
            executor=executor,
            memory_engine=MemoryEngine(),
            memory_storage=storage,
            llm_planner=brain,
        )

    deterministic = build_workflow(StubPlanner(observation_plan()))
    assert deterministic.can_handle("analyse worldai") is True
    result = deterministic.handle_goal("analyse worldai")
    assert result.status == WorkflowStatus.COMPLETED
    assert result.plan.intent is WorkflowIntent.ANALYZE_PROJECT_GAPS
    assert deterministic.llm_planner.calls == 0
    print("DETERMINISTIC WORKFLOW SKIPS THE MODEL: OK")

    fallback = build_workflow(StubPlanner(observation_plan()))
    assert fallback.can_handle("un objectif totalement inconnu") is True
    result = fallback.handle_goal("un objectif totalement inconnu")
    assert result.status == WorkflowStatus.COMPLETED
    assert result.plan.intent is WorkflowIntent.LLM_GOAL
    assert len(result.steps) == 2
    assert fallback.llm_planner.calls == 1
    consulted = [
        e for e in observed if e.type is EventType.LLM_ROUTE_CONSULTED
    ][-1]
    assert consulted.payload["used"] is True
    assert consulted.payload["kind"] == "workflow"
    assert result.summary["intent"] == "LLM_GOAL"
    assert result.memory_record_id is not None
    print("MODEL WORKFLOW PLAN EXECUTES THROUGH PERMISSION ENGINE: OK")

    broken = build_workflow(
        StubPlanner(
            ModelWorkflowProposal(
                raw_response="",
                plan=None,
                rejected_reason="model response absent or not parseable JSON",
            )
        )
    )
    result = broken.handle_goal("un autre objectif inconnu")
    assert result.status == WorkflowStatus.UNSUPPORTED
    assert broken.llm_planner.calls == 1
    consulted = [
        e for e in observed if e.type is EventType.LLM_ROUTE_CONSULTED
    ][-1]
    assert consulted.payload["used"] is False
    assert consulted.payload["rejected_reason"]
    print("MODEL FAILURE DEGRADES TO HONEST UNSUPPORTED WORKFLOW: OK")

    rogue = OllamaWorkflowPlanner(
        registry,
        complete=lambda prompt: '{"steps": [{"tool_name": "rm.rf.everything", '
        '"arguments": {}, "purpose": "delete"}]}',
    )
    proposal = rogue.propose("nettoie tout")
    assert proposal.plan is None
    assert proposal.rejected_reason == "tool not registered: 'rm.rf.everything'"
    print("UNREGISTERED MODEL TOOL REJECTED AT PLANNING: OK")

    bound = OllamaWorkflowPlanner(
        registry,
        complete=lambda prompt: '{"steps": ['
        + ",".join(
            '{"tool_name": "project.status", "arguments": {}, "purpose": "x"}'
            for _ in range(9)
        )
        + "]}",
    )
    proposal = bound.propose(" objectif boucle ")
    assert proposal.plan is None
    assert "8-step bound" in proposal.rejected_reason
    print("STEP BOUND ENFORCED: OK")

    storage.close()
    print("CORE LLM WORKFLOW PLANNER WIRING: ALL TESTS PASSED")
