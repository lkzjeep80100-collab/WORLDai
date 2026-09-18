from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable
import unicodedata
import uuid

from registry import ToolRegistry, ToolNotFound


class RouteIntent(str, Enum):
    PROJECT_STATUS = "PROJECT_STATUS"
    OPEN_ANDROID_SETTINGS = "OPEN_ANDROID_SETTINGS"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass(frozen=True)
class RoutePlan:
    intent: RouteIntent
    tool_name: str | None
    arguments: dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    memory_records_considered: int = 0
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @property
    def executable(self) -> bool:
        return self.tool_name is not None


def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    without_marks = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return " ".join(without_marks.lower().strip().split())


class BrainRouter:
    """
    Deterministic Brain Router v0.1.

    This first router deliberately does not call an LLM. It proves the full
    CORE routing contract with an auditable, deterministic intent that maps a
    user message to a registered tool. Future model-backed routing can replace
    the intent detector without changing the execution/permission boundary.
    """

    PROJECT_STATUS_PATTERNS = (
        "etat du projet",
        "status du projet",
        "project status",
        "etat de worldai",
        "status de worldai",
        "ou en sommes nous",
        "ou en sommes-nous",
        "where are we with worldai",
    )

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def _tool_available(self, name: str) -> bool:
        try:
            self.registry.get(name)
            return True
        except ToolNotFound:
            return False

    def route(
        self,
        message: str,
        *,
        memory_context: Iterable[Any] = (),
    ) -> RoutePlan:
        if not isinstance(message, str) or not message.strip():
            raise ValueError("message must be a non-empty string")

        normalized = _normalize(message)
        memory_count = sum(1 for _ in memory_context)

        wants_settings = (
            "reglages" in normalized
            or "parametres" in normalized
            or "open settings" in normalized
        )
        if wants_settings and self._tool_available("android.app.open"):
            return RoutePlan(
                intent=RouteIntent.OPEN_ANDROID_SETTINGS,
                tool_name="android.app.open",
                arguments={"package": "com.android.settings"},
                reason="Explicit request to open Android Settings",
                memory_records_considered=memory_count,
            )

        if any(pattern in normalized for pattern in self.PROJECT_STATUS_PATTERNS):
            if not self._tool_available("project.status"):
                return RoutePlan(
                    intent=RouteIntent.UNSUPPORTED,
                    tool_name=None,
                    reason="project.status is not registered",
                    memory_records_considered=memory_count,
                )
            return RoutePlan(
                intent=RouteIntent.PROJECT_STATUS,
                tool_name="project.status",
                arguments={},
                reason="Message requests the current WORLDai project state",
                memory_records_considered=memory_count,
            )

        return RoutePlan(
            intent=RouteIntent.UNSUPPORTED,
            tool_name=None,
            reason="No deterministic v0.1 route matches this message",
            memory_records_considered=memory_count,
        )
