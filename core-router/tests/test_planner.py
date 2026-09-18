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
from planner import MultiStepPlanner, WorkflowIntent

registry = build_default_registry(ROOT)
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

unsupported = planner.plan("Raconte-moi une histoire")
assert unsupported.intent == WorkflowIntent.UNSUPPORTED
assert not unsupported.steps
print("UNKNOWN GOAL NOT INVENTED: OK")

print("MULTI-STEP PLANNER: PASS")
