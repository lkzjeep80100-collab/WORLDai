from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-router" / "src",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
):
    sys.path.insert(0, str(path))

from local_tools import build_default_registry
from permissions import RiskLevel
from registry import ToolDefinition
from router import BrainRouter, RouteIntent
from verification import always_verified


registry = build_default_registry(ROOT)
registry.register(
    ToolDefinition(
        name="android.app.open",
        description="Test explicit Android app launch",
        risk=RiskLevel.REVERSIBLE,
        affected_systems=("Android",),
        handler=lambda args: {"foreground_package": args["package"]},
        verifier=always_verified,
    )
)
registry.register(
    ToolDefinition(
        name="terminal.python_test",
        description="Test fixed repository Python route",
        risk=RiskLevel.SENSITIVE,
        affected_systems=("WORLDai", "tests"),
        handler=lambda args: {"path": args["path"], "exit_code": 0},
        verifier=always_verified,
    )
)
for name, risk in (
    ("terminal.git_cached_diff_check", RiskLevel.OBSERVATION),
    ("terminal.git_stage", RiskLevel.REVERSIBLE),
    ("terminal.git_commit", RiskLevel.REVERSIBLE),
    ("terminal.git_push_main", RiskLevel.MODERATE_EXTERNAL),
):
    registry.register(
        ToolDefinition(
            name=name,
            description=f"Test route for {name}",
            risk=risk,
            affected_systems=("WORLDai", "git"),
            handler=lambda args: {"ok": True},
            verifier=always_verified,
        )
    )
router = BrainRouter(registry)

plan = router.route("Donne-moi l’état du projet WORLDai", memory_context=[object(), object()])
assert plan.intent == RouteIntent.PROJECT_STATUS
assert plan.tool_name == "project.status"
assert plan.arguments == {}
assert plan.memory_records_considered == 2
print("PROJECT STATUS INTENT ROUTED: OK")

settings = router.route("Ouvre les réglages")
assert settings.intent == RouteIntent.OPEN_ANDROID_SETTINGS
assert settings.tool_name == "android.app.open"
assert settings.arguments == {"package": "com.android.settings"}
print("EXPLICIT ANDROID SETTINGS ACTION ROUTED: OK")

staged = router.route("stage core integration")
assert staged.intent == RouteIntent.GIT_STAGE
assert staged.tool_name == "terminal.git_stage"
assert staged.arguments["paths"] == list(BrainRouter.CORE_INTEGRATION_PATHS)
print("BOUNDED CORE STAGE ROUTED: OK")

cached = router.route("git cached diff check")
assert cached.intent == RouteIntent.GIT_CACHED_DIFF_CHECK
assert cached.tool_name == "terminal.git_cached_diff_check"
print("CACHED DIFF CHECK ROUTED: OK")

committed = router.route("commit core integration")
assert committed.intent == RouteIntent.GIT_COMMIT
assert committed.tool_name == "terminal.git_commit"
assert committed.arguments["message"] == (
    "integrate scoped terminal approvals and runtime bridge"
)
print("BOUNDED CORE COMMIT ROUTED: OK")

pushed = router.route("push core main")
assert pushed.intent == RouteIntent.GIT_PUSH_MAIN
assert pushed.tool_name == "terminal.git_push_main"
assert pushed.arguments == {}
print("BOUNDED MAIN PUSH ROUTED: OK")

task_runtime = router.route("test task runtime")
assert task_runtime.intent == RouteIntent.RUN_REPOSITORY_TEST
assert task_runtime.tool_name == "terminal.python_test"
assert task_runtime.arguments == {
    "path": "core-orchestrator/tests/test_task_runtime.py"
}
print("FIXED TASK RUNTIME TEST ROUTED: OK")

approval_transport = router.route("test approval transport")
assert approval_transport.intent == RouteIntent.RUN_REPOSITORY_TEST
assert approval_transport.tool_name == "terminal.python_test"
assert approval_transport.arguments == {
    "path": "core-android/tests/test_approval_transport.py"
}
print("FIXED APPROVAL TRANSPORT TEST ROUTED: OK")

unsupported = router.route("Raconte-moi une histoire")
assert unsupported.intent == RouteIntent.UNSUPPORTED
assert unsupported.tool_name is None
print("UNKNOWN INTENT NOT INVENTED: OK")

print("BRAIN ROUTER: PASS")
