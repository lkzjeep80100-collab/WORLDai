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
from executor import ToolExecutor
from memory_engine import MemoryEngine
from multi_step import MultiStepLoop, WorkflowStatus
from permissions import Authorization, PermissionEngine, RiskLevel
from planner import MultiStepPlanner
from registry import ToolDefinition, ToolRegistry
from runtime import CoreRuntime
from sqlite_adapter import SQLiteMemoryStorage
from verification import always_verified
from workflow_journal import (
    WorkflowJournalStatus,
    WorkflowJournalStepStatus,
    WorkflowJournalStore,
)

PACKAGE = "ai.world.core"
SERVICE = "core-interaction"
calls = {"open": 0, "observe": 0, "perform": 0}

def install(store, authority, *, action, scope):
    auth = Authorization(
        action=action,
        actor="CORE",
        max_risk=RiskLevel.MODERATE_EXTERNAL,
        destination=PACKAGE,
        service=SERVICE,
        permission_scope=scope,
        granted_by="test-founder",
    )
    return store.install(authority.issue(auth))

with tempfile.TemporaryDirectory() as tmpdir:
    tmp = Path(tmpdir)
    authority = AuthorizationAuthority.open_or_create(tmp / "authority.key")
    auth_store = SignedAuthorizationStore(
        tmp / "authorizations.jsonl",
        authority=authority,
    )
    permissions = PermissionEngine(auth_store)
    registry = ToolRegistry()

    registry.register(ToolDefinition(
        name="interaction.open",
        description="Fixture CORE Browser open",
        risk=RiskLevel.REVERSIBLE,
        affected_systems=("Android", "CORE Browser"),
        permission_context=lambda args: {
            "service": SERVICE,
            "destination": args.get("expected_package"),
            "permission_scope": "open-v2",
        },
        handler=lambda args: (
            calls.__setitem__("open", calls["open"] + 1)
            or {"after_package": PACKAGE}
        ),
        verifier=always_verified,
    ))
    registry.register(ToolDefinition(
        name="interaction.observe",
        description="Fixture verified DOM observation",
        risk=RiskLevel.MODERATE_EXTERNAL,
        affected_systems=("Android", "CORE Browser"),
        permission_context=lambda args: {
            "service": SERVICE,
            "destination": args.get("expected_package"),
            "permission_scope": "observe-v2",
        },
        handler=lambda args: (
            calls.__setitem__("observe", calls["observe"] + 1)
            or {
                "channel": "browser",
                "package": PACKAGE,
                "signature": "0" * 64,
                "item_count": 1,
            }
        ),
        verifier=always_verified,
    ))
    registry.register(ToolDefinition(
        name="interaction.perform",
        description="Fixture atomic verified swipe",
        risk=RiskLevel.MODERATE_EXTERNAL,
        affected_systems=("Android", "CORE Browser"),
        permission_context=lambda args: {
            "service": SERVICE,
            "destination": args.get("expected_package"),
            "permission_scope": "interactive-v2",
        },
        handler=lambda args: (
            calls.__setitem__("perform", calls["perform"] + 1)
            or {
                "postcondition_met": True,
                "action_result": {"package_after": PACKAGE},
            }
        ),
        verifier=always_verified,
    ))

    runtime = CoreRuntime(tmp / "events.jsonl")
    memory_storage = SQLiteMemoryStorage(tmp / "memory.db")
    executor = ToolExecutor(
        registry=registry,
        permissions=permissions,
        runtime=runtime,
        audit=AuditLog(tmp / "audit.jsonl"),
    )
    journals = WorkflowJournalStore(tmp / "workflows")
    workflow = MultiStepLoop(
        runtime=runtime,
        planner=MultiStepPlanner(registry),
        executor=executor,
        memory_engine=MemoryEngine(),
        memory_storage=memory_storage,
        journal_store=journals,
    )

    goal = "test mission interaction core browser"
    workflow_id = "v015-core-browser-mission"

    first = workflow.handle_goal(goal, workflow_id=workflow_id)
    assert first.status == WorkflowStatus.PERMISSION_REQUIRED
    assert calls == {"open": 1, "observe": 0, "perform": 0}
    assert runtime.lifecycle.state.value == "LISTEN"
    journal = journals.load(workflow_id)
    assert journal.status == WorkflowJournalStatus.WAITING_PERMISSION
    assert [step.status.value for step in journal.steps] == [
        "COMPLETED", "WAITING_PERMISSION", "PENDING", "PENDING"
    ]
    print("PASS 1: OPEN PERSISTED; OBSERVE WAITS; LIFECYCLE LISTEN")

    install(auth_store, authority, action="interaction.observe", scope="observe-v2")
    second = workflow.handle_goal(goal, workflow_id=workflow_id)
    assert second.status == WorkflowStatus.PERMISSION_REQUIRED
    assert calls == {"open": 1, "observe": 1, "perform": 0}
    assert runtime.lifecycle.state.value == "LISTEN"
    journal = journals.load(workflow_id)
    assert [step.status.value for step in journal.steps] == [
        "COMPLETED", "COMPLETED", "WAITING_PERMISSION", "PENDING"
    ]
    print("PASS 2: COMPLETED STEPS NOT REPLAYED; PERFORM WAITS")

    install(
        auth_store,
        authority,
        action="interaction.perform",
        scope="interactive-v2",
    )
    third = workflow.handle_goal(goal, workflow_id=workflow_id)
    assert third.status == WorkflowStatus.COMPLETED
    assert calls == {"open": 1, "observe": 2, "perform": 1}
    assert third.summary["pre_observed"] is True
    assert third.summary["post_observed"] is True
    assert third.summary["action_verified"] is True
    journal = journals.load(workflow_id)
    assert journal.status == WorkflowJournalStatus.COMPLETED
    assert all(step.status.value == "COMPLETED" for step in journal.steps)
    print("PASS 3: DURABLE OPEN->OBSERVE->PERFORM->OBSERVE COMPLETED")

    before = dict(calls)
    replay = workflow.handle_goal(goal, workflow_id=workflow_id)
    assert replay.status == WorkflowStatus.COMPLETED
    assert calls == before
    print("PASS 4: COMPLETED MISSION REPLAY EXECUTES ZERO TOOLS")

    crash_id = "v015-uncertain-action"
    crash_plan = workflow.planner.plan(goal)
    crash_journal = journals.create(
        workflow_id=crash_id,
        goal=goal,
        actor="CORE",
        source="test",
        plan=crash_plan,
    )
    crash_journal = journals.update_step(
        crash_journal,
        3,
        status=WorkflowJournalStepStatus.RUNNING,
        attempts=1,
    )
    before_crash_recovery = dict(calls)
    recovered = workflow.handle_goal(goal, workflow_id=crash_id)
    assert recovered.status == WorkflowStatus.FAILED
    assert calls == before_crash_recovery
    crash_journal = journals.load(crash_id)
    assert crash_journal.status == WorkflowJournalStatus.FAILED
    print("PASS 5: UNCERTAIN L2 ACTION IS NEVER AUTO-REPLAYED")

    memory_storage.close()

print("CORE DURABLE VERIFIED INTERACTION MISSION v0.15: PASS")
