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

unsupported = router.route("Raconte-moi une histoire")
assert unsupported.intent == RouteIntent.UNSUPPORTED
assert unsupported.tool_name is None
print("UNKNOWN INTENT NOT INVENTED: OK")

print("BRAIN ROUTER: PASS")
