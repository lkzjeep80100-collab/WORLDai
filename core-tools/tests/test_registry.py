from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
):
    sys.path.insert(0, str(path))

from permissions import RiskLevel
from registry import DuplicateTool, ToolDefinition, ToolRegistry
from verification import always_verified


registry = ToolRegistry()
handler = lambda args: args

definition = ToolDefinition(
    name="test.echo",
    description="Test tool",
    risk=RiskLevel.OBSERVATION,
    affected_systems=("tests",),
    handler=handler,
    verifier=always_verified,
)
registry.register(definition)
assert registry.get("test.echo").risk == RiskLevel.OBSERVATION
print("REGISTERED RISK SOURCE OF TRUTH: OK")

try:
    registry.register(definition)
except DuplicateTool:
    print("DUPLICATE TOOL BLOCKED: OK")
else:
    raise RuntimeError("Duplicate tool registration was accepted")

assert [tool.name for tool in registry.list()] == ["test.echo"]
print("TOOL REGISTRY: PASS")
