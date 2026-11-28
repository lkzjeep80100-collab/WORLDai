from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-router" / "src",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
):
    sys.path.insert(0, str(path))

from permissions import RiskLevel
from registry import ToolRegistry, ToolDefinition
from router import BrainRouter, RouteIntent
from verification import always_verified
from llm_router import OllamaBrain


def build_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="project.status",
            description="Observation of WORLDai project state",
            risk=RiskLevel.OBSERVATION,
            affected_systems=("WORLDai",),
            handler=lambda args: {"ok": True},
            verifier=always_verified,
        )
    )
    registry.register(
        ToolDefinition(
            name="terminal.git_status",
            description="Read-only git status",
            risk=RiskLevel.OBSERVATION,
            affected_systems=("WORLDai", "git"),
            handler=lambda args: {"ok": True},
            verifier=always_verified,
        )
    )
    return registry


def model_returning(payload: str):
    def complete(prompt: str) -> str:
        return payload
    return complete


def model_echoing_args(prompt: str) -> str:
    message = prompt.rsplit("User message:", 1)[1].strip()
    return message


deterministic = BrainRouter(build_registry())

brain = OllamaBrain(
    build_registry(),
    complete=model_returning(
        '{"intent": "PROJECT_STATUS", "tool_name": "project.status", "arguments": {}}'
    ),
)
proposal = brain.route(
    "donne-moi l'état du projet", memory_context=[1, 2], deterministic=deterministic
)
assert proposal.plan is not None
assert proposal.plan.intent == RouteIntent.PROJECT_STATUS
assert proposal.plan.tool_name == "project.status"
assert proposal.plan.memory_records_considered == 2
assert proposal.rejected_reason is None
assert proposal.raw_response == ""

model_project = OllamaBrain(
    build_registry(), complete=model_returning(
        '{"intent": "PROJECT_STATUS", "tool_name": "project.status", "arguments": {}}'
    )
)
proposal = model_project.route(
    "raconte-moi une histoire en vers", memory_context=(), deterministic=deterministic
)
assert proposal.plan is not None
assert proposal.plan.intent == RouteIntent.PROJECT_STATUS
assert proposal.plan.tool_name == "project.status"
assert "permission engine" in proposal.plan.reason

model_unknown_intent = OllamaBrain(
    build_registry(), complete=model_returning(
        '{"intent": "DELETE_EVERYTHING", "tool_name": "project.status", "arguments": {}}'
    )
)
proposal = model_unknown_intent.route(
    "raconte-moi une histoire", memory_context=(), deterministic=deterministic
)
assert proposal.plan is None
assert "unknown intent" in proposal.rejected_reason

model_unknown_tool = OllamaBrain(
    build_registry(), complete=model_returning(
        '{"intent": "PROJECT_STATUS", "tool_name": "file.delete_all", "arguments": {}}'
    )
)
proposal = model_unknown_tool.route(
    "raconte-moi une histoire", memory_context=(), deterministic=deterministic
)
assert proposal.plan is None
assert "tool not registered" in proposal.rejected_reason

model_unsupported = OllamaBrain(
    build_registry(), complete=model_returning(
        '{"intent": "UNSUPPORTED", "tool_name": null, "arguments": {}}'
    )
)
proposal = model_unsupported.route(
    "raconte-moi une histoire", memory_context=(), deterministic=deterministic
)
assert proposal.plan is None
assert "declared the message unsupported" in proposal.rejected_reason

model_garbage = OllamaBrain(
    build_registry(), complete=model_returning("je ne sais pas vraiment...")
)
proposal = model_garbage.route(
    "raconte-moi une histoire", memory_context=(), deterministic=deterministic
)
assert proposal.plan is None
assert "not parseable JSON" in proposal.rejected_reason

model_empty = OllamaBrain(build_registry(), complete=model_returning(""))
proposal = model_empty.route(
    "raconte-moi une histoire", memory_context=(), deterministic=deterministic
)
assert proposal.plan is None

model_args_garbage = OllamaBrain(
    build_registry(), complete=model_returning(
        '{"intent": "GIT_STATUS", "tool_name": "terminal.git_status", "arguments": "should-be-dict"}'
    )
)
proposal = model_args_garbage.route(
    "n'importe quoi", memory_context=(), deterministic=deterministic
)
assert proposal.plan is not None
assert proposal.plan.arguments == {}

print("CORE BRAIN OLLAMA: ALL TESTS PASSED")
