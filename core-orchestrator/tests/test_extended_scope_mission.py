from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve()
ROOT = HERE.parents[3] if "remote-v018" in str(HERE) else HERE.parents[2]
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
STAGED = ROOT / "core-android" / "state" / "remote-v018"
if STAGED.is_dir():
    sys.path.insert(0, str(STAGED))

from audit import AuditLog
from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from executor import ToolExecutor
from memory_engine import MemoryEngine
from multi_step import MultiStepLoop, WorkflowStatus
from permissions import Authorization, PermissionEngine, RiskLevel
from planner import MultiStepPlanner
from registry import ToolDefinition, ToolRegistry
from runtime import CoreRuntime
from sqlite_adapter import SQLiteMemoryStorage
from verification import always_verified
from workflow_journal import WorkflowJournalStore

PACKAGE = "ai.world.core"
SERVICE = "core-interaction"

def grant(store, authority, action, scope):
    store.install(authority.issue(Authorization(
        action=action,
        actor="CORE",
        max_risk=RiskLevel.MODERATE_EXTERNAL,
        destination=PACKAGE,
        service=SERVICE,
        permission_scope=scope,
        granted_by="test-founder",
    )))

def dom(text, signature):
    return {
        "channel": "browser",
        "package": PACKAGE,
        "signature": signature * 64,
        "visible_text": [text],
        "item_count": 1,
        "raw": [{
            "tag": "button",
            "text": text,
            "aria_label": "",
            "role": "",
            "disabled": False,
        }],
    }

with tempfile.TemporaryDirectory() as tmpdir:
    tmp = Path(tmpdir)
    authority = AuthorizationAuthority.open_or_create(tmp / "authority.key")
    store = SignedAuthorizationStore(
        tmp / "authorizations.jsonl",
        authority=authority,
    )
    grant(store, authority, "interaction.observe", "observe-v2")
    grant(store, authority, "interaction.perform", "interactive-v2")
    registry = ToolRegistry()
    calls = {"open": 0, "observe": 0, "perform": []}
    states = [
        dom("RÉCLAMER UNE RÉCOMPENSE", "a"),
        dom("Commencer", "b"),
        dom("Done", "c"),
    ]

    registry.register(ToolDefinition(
        name="interaction.open",
        description="extended scope fixture open",
        risk=RiskLevel.REVERSIBLE,
        affected_systems=("browser",),
        handler=lambda args: (
            calls.__setitem__("open", calls["open"] + 1)
            or {"after_package": PACKAGE}
        ),
        verifier=always_verified,
    ))

    def observe(args):
        index = calls["observe"]
        calls["observe"] += 1
        return states[min(index, len(states) - 1)]

    registry.register(ToolDefinition(
        name="interaction.observe",
        description="extended scope fixture observe",
        risk=RiskLevel.MODERATE_EXTERNAL,
        affected_systems=("browser",),
        permission_context=lambda args: {
            "service": SERVICE,
            "destination": PACKAGE,
            "permission_scope": "observe-v2",
        },
        handler=observe,
        verifier=always_verified,
    ))

    def perform(args):
        action = args["action"]
        kind = action["kind"]
        if kind == "swipe":
            calls["perform"].append("swipe")
            return {
                "postcondition_met": True,
                "action_kind": "swipe",
                "action_result": {"package_after": PACKAGE},
            }
        selector = action["selector"]
        calls["perform"].append(selector)
        return {
            "postcondition_met": True,
            "action_kind": "dom_click",
            "action_result": {
                "clicked": True,
                "text": selector,
                "package_after": PACKAGE,
            },
        }

    registry.register(ToolDefinition(
        name="interaction.perform",
        description="extended scope fixture perform",
        risk=RiskLevel.MODERATE_EXTERNAL,
        affected_systems=("browser",),
        permission_context=lambda args: {
            "service": SERVICE,
            "destination": PACKAGE,
            "permission_scope": "interactive-v2",
        },
        handler=perform,
        verifier=always_verified,
    ))

    runtime = CoreRuntime(tmp / "events.jsonl")
    memory = SQLiteMemoryStorage(tmp / "memory.db")
    workflow = MultiStepLoop(
        runtime=runtime,
        planner=MultiStepPlanner(registry),
        executor=ToolExecutor(
            registry=registry,
            permissions=PermissionEngine(store),
            runtime=runtime,
            audit=AuditLog(tmp / "audit.jsonl"),
        ),
        memory_engine=MemoryEngine(),
        memory_storage=memory,
        journal_store=WorkflowJournalStore(tmp / "workflows"),
    )

    result = workflow.handle_goal(
        "test mission objectif core browser",
        workflow_id="v018-extended-test",
    )
    assert result.status == WorkflowStatus.COMPLETED
    assert calls["open"] == 1
    assert calls["observe"] == 3
    assert calls["perform"] == ["swipe", "Commencer"]
    assert result.summary["objective_reached"] is True
    assert result.summary["terminal_label"] == "Done"
    assert result.summary["scrolls_performed"] == 1
    assert result.summary["clicked_labels"] == ["Commencer"]
    assert result.summary["extended_reversible_policy"] is True
    print("SENSITIVE CONTROL SKIPPED VIA BOUNDED SCROLL: OK")
    print("EXPANDED SAFE LABEL CLICKED: OK")
    print("TERMINAL GOAL VERIFIED AFTER EXTENDED NAVIGATION: OK")

    planner = MultiStepPlanner(registry)
    plan = planner.plan("test mission objectif core browser")
    retry_page = dom("Retry", "r")
    step = planner.continue_plan(
        plan,
        [{"tool": "interaction.observe", "output": retry_page}],
    )
    assert len(step) == 1
    assert step[0].arguments["action"]["selector"] == "Retry"
    print("EXPANDED RECOVERY LABEL IS AUTHORIZED: OK")
    memory.close()

print("CORE EXTENDED REVERSIBLE PERIMETER v0.18: PASS")
