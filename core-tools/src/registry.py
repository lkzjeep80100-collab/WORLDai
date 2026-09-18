from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from permissions import RiskLevel
from verification import Verifier


ToolHandler = Callable[[dict[str, Any]], Any]
PermissionContextBuilder = Callable[[dict[str, Any]], dict[str, Any]]


def empty_permission_context(_: dict[str, Any]) -> dict[str, Any]:
    return {}


class ToolRegistryError(RuntimeError):
    pass


class ToolNotFound(ToolRegistryError):
    pass


class DuplicateTool(ToolRegistryError):
    pass


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    risk: RiskLevel
    affected_systems: tuple[str, ...]
    handler: ToolHandler
    verifier: Verifier
    permission_context: PermissionContextBuilder = empty_permission_context

    def __post_init__(self) -> None:
        if not self.name or "." not in self.name:
            raise ValueError("Tool names must be namespaced, for example file.read")
        if not self.description.strip():
            raise ValueError("Tool description is required")
        if not self.affected_systems:
            raise ValueError("At least one affected system is required")


class ToolRegistry:
    """
    Registry is the source of truth for tool risk.

    Callers provide a tool name and arguments. They never provide or
    override the registered risk level at execution time.
    """

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, definition: ToolDefinition) -> None:
        if definition.name in self._tools:
            raise DuplicateTool(f"Tool already registered: {definition.name}")
        self._tools[definition.name] = definition

    def get(self, name: str) -> ToolDefinition:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise ToolNotFound(f"Unknown tool: {name}") from exc

    def list(self) -> tuple[ToolDefinition, ...]:
        return tuple(self._tools[name] for name in sorted(self._tools))
