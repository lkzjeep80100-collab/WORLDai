from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
    ROOT / "core-runtime" / "src",
):
    sys.path.insert(0, str(path))

from audit import AuditLog
from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from events import EventType
from executor import ToolExecutor, ToolStatus
from lifecycle import CoreState
from local_tools import build_default_registry
from permissions import Authorization, PermissionEngine, RiskLevel
from registry import ToolDefinition, ToolRegistry
from runtime import CoreRuntime
from verification import VerificationResult, always_verified


def plan(runtime):
    if runtime.lifecycle.state == CoreState.LISTEN:
        runtime.transition(CoreState.THINK)
        runtime.transition(CoreState.PLAN)


with tempfile.TemporaryDirectory() as tmp:
    audit = AuditLog(Path(tmp) / "audit.jsonl")
    runtime = CoreRuntime()
    authority = AuthorizationAuthority.open_or_create(Path(tmp) / "authority.key")
    authorization_store = SignedAuthorizationStore(
        Path(tmp) / "authorizations.jsonl", authority=authority
    )
    permissions = PermissionEngine(authorization_store)
    registry = build_default_registry(ROOT)
    observed = []
    runtime.events.subscribe_all(observed.append)
    runtime.start()
    plan(runtime)

    result = ToolExecutor(
        registry=registry,
        permissions=permissions,
        runtime=runtime,
        audit=audit,
    ).execute("project.status", arguments={"risk": 4})

    # Caller-supplied "risk" is just a handler argument and must not override
    # the registered risk. project.status rejects arguments, so execution fails
    # after permission ALLOW, proving permission risk came from registry.
    assert result.permission.risk == RiskLevel.OBSERVATION
    assert result.status == ToolStatus.FAILED
    assert runtime.lifecycle.state == CoreState.LISTEN
    print("CALLER CANNOT OVERRIDE TOOL RISK: OK")

    plan(runtime)
    result = ToolExecutor(
        registry=registry,
        permissions=permissions,
        runtime=runtime,
        audit=audit,
    ).execute("project.status")
    assert result.status == ToolStatus.COMPLETED
    assert result.output["all_expected_present"] is True
    assert runtime.lifecycle.state == CoreState.LISTEN
    assert any(e.type == EventType.TOOL_COMPLETED for e in observed)
    print("END-TO-END SAFE TOOL: OK")

    counter = {"calls": 0}
    guarded_registry = ToolRegistry()

    def guarded_handler(args):
        counter["calls"] += 1
        return {"ok": True}

    guarded_registry.register(
        ToolDefinition(
            name="workflow.change",
            description="Test moderate external action",
            risk=RiskLevel.MODERATE_EXTERNAL,
            affected_systems=("test-service",),
            handler=guarded_handler,
            verifier=always_verified,
            permission_context=lambda args: {"service": args.get("service")},
        )
    )

    guarded_executor = ToolExecutor(
        registry=guarded_registry,
        permissions=permissions,
        runtime=runtime,
        audit=audit,
    )

    plan(runtime)
    ask = guarded_executor.execute("workflow.change", arguments={"service": "service-A"})
    assert ask.status == ToolStatus.PERMISSION_REQUIRED
    assert ask.arguments == {"service": "service-A"}
    assert counter["calls"] == 0
    assert runtime.lifecycle.state == CoreState.ASK
    print("UNAUTHORIZED TOOL NOT EXECUTED: OK")

    authorization_store.install(
        authority.issue(
            Authorization(
                action="workflow.change",
                max_risk=RiskLevel.MODERATE_EXTERNAL,
                service="service-A",
                granted_by="founder",
            )
        )
    )
    allowed = guarded_executor.execute("workflow.change", arguments={"service": "service-A"})
    assert allowed.status == ToolStatus.COMPLETED
    assert counter["calls"] == 1
    assert runtime.lifecycle.state == CoreState.LISTEN
    print("ASK ONCE THEN EXECUTE THROUGH TOOL PIPELINE: OK")

    plan(runtime)
    expanded = guarded_executor.execute("workflow.change", arguments={"service": "service-B"})
    assert expanded.status == ToolStatus.PERMISSION_REQUIRED
    assert counter["calls"] == 1
    assert runtime.lifecycle.state == CoreState.ASK
    runtime.transition(CoreState.LISTEN)
    print("MATERIAL TOOL SCOPE DOES NOT EXPAND: OK")

    failing_registry = ToolRegistry()
    failing_registry.register(
        ToolDefinition(
            name="test.unverified",
            description="Returns output that fails verification",
            risk=RiskLevel.OBSERVATION,
            affected_systems=("tests",),
            handler=lambda args: {"value": 1},
            verifier=lambda args, result: VerificationResult(False, "intentional verification failure"),
        )
    )
    failing_executor = ToolExecutor(
        registry=failing_registry,
        permissions=permissions,
        runtime=runtime,
        audit=audit,
    )
    plan(runtime)
    failed = failing_executor.execute("test.unverified")
    assert failed.status == ToolStatus.FAILED
    assert failed.error == "verification_failed"
    assert runtime.lifecycle.state == CoreState.LISTEN
    print("VERIFICATION FAILURE BLOCKS SUCCESS: OK")

    records = audit.read_all()
    assert any(r["result"] == "permission_required" for r in records)
    assert any(r["result"] == "success" for r in records)
    assert any(r["result"] == "failed_verification" for r in records)
    print("TOOL AUDIT TRAIL: OK")

print("TOOL EXECUTOR: PASS")
