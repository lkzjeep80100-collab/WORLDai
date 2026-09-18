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
from router import BrainRouter, RouteIntent


registry = build_default_registry(ROOT)
router = BrainRouter(registry)

plan = router.route("Donne-moi l’état du projet WORLDai", memory_context=[object(), object()])
assert plan.intent == RouteIntent.PROJECT_STATUS
assert plan.tool_name == "project.status"
assert plan.arguments == {}
assert plan.memory_records_considered == 2
print("PROJECT STATUS INTENT ROUTED: OK")

unsupported = router.route("Raconte-moi une histoire")
assert unsupported.intent == RouteIntent.UNSUPPORTED
assert unsupported.tool_name is None
print("UNKNOWN INTENT NOT INVENTED: OK")

print("BRAIN ROUTER: PASS")
