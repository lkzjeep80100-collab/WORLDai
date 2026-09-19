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
registry.register(
    ToolDefinition(
        name="android.ui.inspect",
        description="Test Android hierarchy inspection",
        risk=RiskLevel.MODERATE_EXTERNAL,
        affected_systems=("Android", "screen"),
        handler=lambda args: {"package": args["expected_package"], "visible": []},
        verifier=always_verified,
    )
)
registry.register(
    ToolDefinition(
        name="android.ui.action",
        description="Test bounded Android UI action",
        risk=RiskLevel.MODERATE_EXTERNAL,
        affected_systems=("Android", "screen"),
        handler=lambda args: {"kind": args["kind"]},
        verifier=always_verified,
    )
)
registry.register(
    ToolDefinition(
        name="android.app.open",
        description="Test Android package launch",
        risk=RiskLevel.REVERSIBLE,
        affected_systems=("Android", "application"),
        handler=lambda args: {
            "requested_package": args["package"],
            "foreground_package": args["package"],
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

interaction = planner.plan('Appuie sur "Continuer"')
assert interaction.intent == WorkflowIntent.INTERACT_ANDROID_SCREEN
assert interaction.parameters["target"] == "Continuer"
inspect_step = planner.continue_plan(
    interaction,
    [
        {
            "tool": "android.foreground.package",
            "output": {"package": "com.example.app"},
        }
    ],
)
assert len(inspect_step) == 1
assert inspect_step[0].tool_name == "android.ui.inspect"
assert inspect_step[0].arguments == {
    "expected_package": "com.example.app"
}
action_step = planner.continue_plan(
    interaction,
    [
        {
            "tool": "android.foreground.package",
            "output": {"package": "com.example.app"},
        },
        {
            "tool": "android.ui.inspect",
            "output": {
                "package": "com.example.app",
                "node_count": 1,
                "visible": [
                    {
                        "text": "Continuer",
                        "content_desc": "",
                        "bounds": {"center": [50, 75]},
                    }
                ],
            },
        },
    ],
)
assert len(action_step) == 1
assert action_step[0].tool_name == "android.ui.action"
assert action_step[0].arguments == {
    "kind": "tap",
    "expected_package": "com.example.app",
    "x": 50,
    "y": 75,
}
print("VERIFIED VISIBLE NODE -> BOUNDED TAP: OK")

ambiguous = planner.continue_plan(
    interaction,
    [
        {
            "tool": "android.foreground.package",
            "output": {"package": "com.example.app"},
        },
        {
            "tool": "android.ui.inspect",
            "output": {
                "package": "com.example.app",
                "visible": [
                    {"text": "Continuer", "content_desc": "", "bounds": {"center": [1, 1]}},
                    {"text": "Continuer", "content_desc": "", "bounds": {"center": [2, 2]}},
                ],
            },
        },
    ],
)
assert ambiguous == ()
print("AMBIGUOUS SCREEN TARGET DOES NOT ACT: OK")

smoke = planner.plan("Teste interaction écran")
assert smoke.intent == WorkflowIntent.TEST_ANDROID_SCREEN_INTERACTION
assert [step.tool_name for step in smoke.steps] == [
    "android.app.open",
    "android.foreground.package",
]
assert smoke.parameters["fixture_package"] == "com.android.settings"
assert smoke.parameters["target"] == "À propos du téléphone"

smoke_inspect = planner.continue_plan(
    smoke,
    [
        {
            "tool": "android.app.open",
            "output": {
                "requested_package": "com.android.settings",
                "foreground_package": "com.android.settings",
            },
        },
        {
            "tool": "android.foreground.package",
            "output": {"package": "com.android.settings"},
        },
    ],
)
assert len(smoke_inspect) == 1
assert smoke_inspect[0].tool_name == "android.ui.inspect"

smoke_action = planner.continue_plan(
    smoke,
    [
        {
            "tool": "android.app.open",
            "output": {
                "requested_package": "com.android.settings",
                "foreground_package": "com.android.settings",
            },
        },
        {
            "tool": "android.foreground.package",
            "output": {"package": "com.android.settings"},
        },
        {
            "tool": "android.ui.inspect",
            "output": {
                "package": "com.android.settings",
                "node_count": 1,
                "visible": [
                    {
                        "text": "À propos du téléphone",
                        "content_desc": "",
                        "bounds": {"center": [350, 550]},
                    }
                ],
            },
        },
    ],
)
assert len(smoke_action) == 1
assert smoke_action[0].tool_name == "android.ui.action"
assert smoke_action[0].arguments == {
    "kind": "tap",
    "expected_package": "com.android.settings",
    "x": 350,
    "y": 550,
}
print("ANDROID SCREEN INTERACTION SMOKE PLAN: OK")

unsupported = planner.plan("Raconte-moi une histoire")
assert unsupported.intent == WorkflowIntent.UNSUPPORTED
assert not unsupported.steps
print("UNKNOWN GOAL NOT INVENTED: OK")

print("MULTI-STEP PLANNER: PASS")
