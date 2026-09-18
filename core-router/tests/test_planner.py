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
from planner import MultiStepPlanner, WorkflowIntent
from registry import ToolDefinition
from verification import always_verified


registry = build_default_registry(ROOT)

registry.register(
    ToolDefinition(
        name="android.foreground.package",
        description="Test foreground package observation",
        risk=RiskLevel.OBSERVATION,
        affected_systems=("Android",),
        handler=lambda args: {"package": "com.example.app"},
        verifier=always_verified,
    )
)
registry.register(
    ToolDefinition(
        name="android.screen.observe",
        description="Test package-scoped Android screen observation",
        risk=RiskLevel.MODERATE_EXTERNAL,
        affected_systems=("Android", "screen"),
        handler=lambda args: {
            "package": args["expected_package"],
            "node_count": 1,
            "screenshot_sha256": "0" * 64,
        },
        verifier=always_verified,
    )
)

planner = MultiStepPlanner(registry)

plan = planner.plan(
    "Analyse WORLDai et dis-moi ce qu'il manque",
    memory_context=[object(), object()],
)
assert plan.intent == WorkflowIntent.ANALYZE_PROJECT_GAPS
assert [step.tool_name for step in plan.steps] == [
    "project.status",
    "file.read",
    "file.read",
]
assert plan.steps[1].arguments["path"] == "docs/CORE_STATE.md"
assert plan.memory_records_considered == 2
print("MULTI-STEP PROJECT GAP PLAN: OK")

android = planner.plan("Observe mon téléphone")
assert android.intent == WorkflowIntent.INSPECT_ANDROID_SCREEN
assert [step.tool_name for step in android.steps] == [
    "android.foreground.package",
]
continuation = planner.continue_plan(
    android,
    [
        {
            "tool": "android.foreground.package",
            "output": {"package": "com.example.app"},
        }
    ],
)
assert len(continuation) == 1
assert continuation[0].tool_name == "android.screen.observe"
assert continuation[0].arguments["expected_package"] == "com.example.app"
print("ADAPTIVE ANDROID PACKAGE-SCOPED CONTINUATION: OK")

done = planner.continue_plan(
    android,
    [
        {
            "tool": "android.foreground.package",
            "output": {"package": "com.example.app"},
        },
        {
            "tool": "android.screen.observe",
            "output": {"package": "com.example.app"},
        },
    ],
)
assert done == ()
print("ADAPTIVE PLAN TERMINATES AFTER VERIFIED OBSERVATION: OK")

unsupported = planner.plan("Raconte-moi une histoire")
assert unsupported.intent == WorkflowIntent.UNSUPPORTED
assert not unsupported.steps
print("UNKNOWN GOAL NOT INVENTED: OK")

print("MULTI-STEP PLANNER: PASS")
