from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable
import re
import unicodedata
import uuid

from registry import ToolRegistry, ToolNotFound


class RouteIntent(str, Enum):
    PROJECT_STATUS = "PROJECT_STATUS"
    PROJECT_FIND = "PROJECT_FIND"
    GIT_STATUS = "GIT_STATUS"
    RUN_REPOSITORY_TEST = "RUN_REPOSITORY_TEST"
    PYTHON_COMPILE = "PYTHON_COMPILE"
    GIT_DIFF_CHECK = "GIT_DIFF_CHECK"
    GIT_CACHED_DIFF_CHECK = "GIT_CACHED_DIFF_CHECK"
    GIT_STAGE = "GIT_STAGE"
    GIT_COMMIT = "GIT_COMMIT"
    GIT_PUSH_MAIN = "GIT_PUSH_MAIN"
    RUNTIME_RELOAD = "RUNTIME_RELOAD"
    OPEN_ANDROID_SETTINGS = "OPEN_ANDROID_SETTINGS"
    INTERACTION_OBSERVE = "INTERACTION_OBSERVE"
    INTERACTION_OPEN = "INTERACTION_OPEN"
    INTERACTION_PERFORM = "INTERACTION_PERFORM"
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

    CORE_INTEGRATION_PATHS = (
        "core-android/runtime_ctl.sh",
        "core-android/runtime_daemon.py",
        "core-android/src/android_tools.py",
        "core-android/src/approval_transport.py",
        "core-android/tests/test_approval_transport.py",
        "core-android/tests/test_android_tools.py",
        "core-orchestrator/src/bootstrap.py",
        "core-orchestrator/src/multi_step.py",
        "core-orchestrator/src/task_runtime.py",
        "core-orchestrator/tests/test_multi_step.py",
        "core-orchestrator/tests/test_task_runtime.py",
        "core-router/src/planner.py",
        "core-router/src/router.py",
        "core-router/tests/test_planner.py",
        "core-router/tests/test_router.py",
        "core-runtime/src/events.py",
        "core-runtime/src/runtime.py",
        "core-runtime/tests/test_event_bus.py",
        "core-runtime/tests/test_runtime.py",
        "core-tools/src/terminal_tools.py",
        "core-tools/tests/test_terminal_tools.py",
        "docs/CORE_ANDROID_PERSISTENCE_v0.1.1.md",
        "docs/CORE_ANDROID_RUNTIME_v0.2.md",
        "docs/CORE_STATE.md",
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

        if (
            normalized in {
                "ouvre interaction core browser",
                "open interaction core browser",
            }
            and self._tool_available("interaction.open")
        ):
            return RoutePlan(
                intent=RouteIntent.INTERACTION_OPEN,
                tool_name="interaction.open",
                arguments={
                    "kind": "browser",
                    "expected_package": "ai.world.core",
                },
                reason="Explicit verified CORE Browser activity switch",
                memory_records_considered=memory_count,
            )

        if (
            normalized in {
                "observe interaction core browser",
                "inspecte interaction core browser",
                "etat interaction core browser",
            }
            and self._tool_available("interaction.observe")
        ):
            return RoutePlan(
                intent=RouteIntent.INTERACTION_OBSERVE,
                tool_name="interaction.observe",
                arguments={
                    "channel": "browser",
                    "expected_package": "ai.world.core",
                },
                reason="Explicit verified CORE Browser DOM observation",
                memory_records_considered=memory_count,
            )

        interaction_android_observe = re.fullmatch(
            r"(?:observe|inspecte|etat) interaction android "
            r"([a-z0-9_.]+)",
            normalized,
        )
        if (
            interaction_android_observe
            and self._tool_available("interaction.observe")
        ):
            return RoutePlan(
                intent=RouteIntent.INTERACTION_OBSERVE,
                tool_name="interaction.observe",
                arguments={
                    "channel": "android",
                    "expected_package": interaction_android_observe.group(1),
                },
                reason="Explicit verified Android package observation",
                memory_records_considered=memory_count,
            )

        interaction_open = re.fullmatch(
            r"ouvre interaction package ([a-z0-9_.]+)",
            normalized,
        )
        if interaction_open and self._tool_available("interaction.open"):
            return RoutePlan(
                intent=RouteIntent.INTERACTION_OPEN,
                tool_name="interaction.open",
                arguments={
                    "kind": "package",
                    "target_package": interaction_open.group(1),
                },
                reason="Explicit verified Android package switch",
                memory_records_considered=memory_count,
            )

        interaction_tap_text = re.fullmatch(
            r"interaction android ([a-z0-9_.]+) clique texte "
            r"(.+?) puis attend texte (.+)",
            normalized,
        )
        if (
            interaction_tap_text
            and self._tool_available("interaction.perform")
        ):
            return RoutePlan(
                intent=RouteIntent.INTERACTION_PERFORM,
                tool_name="interaction.perform",
                arguments={
                    "channel": "android",
                    "expected_package": interaction_tap_text.group(1),
                    "precondition": {
                        "kind": "text_present",
                        "value": interaction_tap_text.group(2),
                        "exact": False,
                    },
                    "action": {
                        "kind": "tap_text",
                        "text": interaction_tap_text.group(2),
                        "exact": False,
                    },
                    "postcondition": {
                        "kind": "text_present",
                        "value": interaction_tap_text.group(3),
                        "exact": False,
                    },
                    "recovery": "back_once",
                },
                reason=(
                    "Explicit Android text action with verified "
                    "precondition/postcondition"
                ),
                memory_records_considered=memory_count,
            )

        interaction_browser_click = re.fullmatch(
            r"interaction browser clique id ([^ ]+) "
            r"puis attend texte (.+)",
            normalized,
        )
        if (
            interaction_browser_click
            and self._tool_available("interaction.perform")
        ):
            return RoutePlan(
                intent=RouteIntent.INTERACTION_PERFORM,
                tool_name="interaction.perform",
                arguments={
                    "channel": "browser",
                    "expected_package": "ai.world.core",
                    "action": {
                        "kind": "dom_click",
                        "by": "id",
                        "selector": interaction_browser_click.group(1),
                    },
                    "postcondition": {
                        "kind": "text_present",
                        "value": interaction_browser_click.group(2),
                        "exact": False,
                    },
                    "recovery": "back_once",
                },
                reason=(
                    "Explicit CORE Browser DOM click with verified "
                    "postcondition"
                ),
                memory_records_considered=memory_count,
            )

        if (
            normalized == "interaction browser retour puis attend changement"
            and self._tool_available("interaction.perform")
        ):
            return RoutePlan(
                intent=RouteIntent.INTERACTION_PERFORM,
                tool_name="interaction.perform",
                arguments={
                    "channel": "browser",
                    "expected_package": "ai.world.core",
                    "action": {"kind": "back"},
                    "postcondition": {"kind": "state_changed"},
                    "timeout_seconds": 2.5,
                },
                reason=(
                    "Explicit reversible CORE Browser back action with "
                    "verified state-change postcondition"
                ),
                memory_records_considered=memory_count,
            )

        if (
            normalized == "interaction core browser swipe test"
            and self._tool_available("interaction.perform")
        ):
            return RoutePlan(
                intent=RouteIntent.INTERACTION_PERFORM,
                tool_name="interaction.perform",
                arguments={
                    "channel": "android",
                    "expected_package": "ai.world.core",
                    "action": {
                        "kind": "swipe",
                        "x1": 500,
                        "y1": 1200,
                        "x2": 500,
                        "y2": 1150,
                        "duration_ms": 150,
                    },
                    "ensure_foreground": True,
                    "postcondition": {
                        "kind": "native_package_equals",
                        "value": "ai.world.core",
                    },
                    "timeout_seconds": 1.0,
                },
                reason=(
                    "Bounded reversible swipe inside CORE Browser with "
                    "atomic foreground assurance and verified package postcondition"
                ),
                memory_records_considered=memory_count,
            )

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

        wants_runtime_reload = ("recharge runtime core" in normalized or "reload runtime core" in normalized)
        if wants_runtime_reload and self._tool_available("terminal.runtime_reload_request"):
            return RoutePlan(
                intent=RouteIntent.RUNTIME_RELOAD,
                tool_name="terminal.runtime_reload_request",
                arguments={},
                reason="Explicit request for controlled CORE runtime self-reload",
                memory_records_considered=memory_count,
            )

        wants_git_diff_check = ("git diff check" in normalized or "verifie le diff git" in normalized or "verifie diff git" in normalized)
        if wants_git_diff_check and self._tool_available("terminal.git_diff_check"):
            return RoutePlan(
                intent=RouteIntent.GIT_DIFF_CHECK,
                tool_name="terminal.git_diff_check",
                arguments={},
                reason="Explicit request for fixed git diff whitespace validation",
                memory_records_considered=memory_count,
            )

        wants_cached_check = (
            "git cached diff check" in normalized
            or "verifie le diff git stage" in normalized
        )
        if (
            wants_cached_check
            and self._tool_available("terminal.git_cached_diff_check")
        ):
            return RoutePlan(
                intent=RouteIntent.GIT_CACHED_DIFF_CHECK,
                tool_name="terminal.git_cached_diff_check",
                arguments={},
                reason="Explicit request to validate the staged git diff",
                memory_records_considered=memory_count,
            )

        wants_stage_core = (
            "stage core integration" in normalized
            or "stage core update" in normalized
        )
        if wants_stage_core and self._tool_available("terminal.git_stage"):
            return RoutePlan(
                intent=RouteIntent.GIT_STAGE,
                tool_name="terminal.git_stage",
                arguments={"paths": list(self.CORE_INTEGRATION_PATHS)},
                reason="Explicit request to stage the bounded CORE integration file set",
                memory_records_considered=memory_count,
            )

        wants_commit_core = (
            "commit core integration" in normalized
            or "commit core update" in normalized
        )
        if wants_commit_core and self._tool_available("terminal.git_commit"):
            return RoutePlan(
                intent=RouteIntent.GIT_COMMIT,
                tool_name="terminal.git_commit",
                arguments={
                    "message": (
                        "add bounded Android screen interaction workflow"
                    )
                },
                reason="Explicit request to commit the already staged CORE integration",
                memory_records_considered=memory_count,
            )

        wants_push_core = (
            "push core main" in normalized
            or "push worldai main" in normalized
        )
        if wants_push_core and self._tool_available("terminal.git_push_main"):
            return RoutePlan(
                intent=RouteIntent.GIT_PUSH_MAIN,
                tool_name="terminal.git_push_main",
                arguments={},
                reason="Explicit request to push WORLDai main to origin",
                memory_records_considered=memory_count,
            )

        wants_python_compile = ("compile terminal tools" in normalized or "verifie syntaxe terminal tools" in normalized)
        if wants_python_compile and self._tool_available("terminal.python_compile"):
            return RoutePlan(
                intent=RouteIntent.PYTHON_COMPILE,
                tool_name="terminal.python_compile",
                arguments={"path": "core-tools/src/terminal_tools.py"},
                reason="Explicit request to syntax-check the CORE terminal tools source",
                memory_records_considered=memory_count,
            )

        wants_git_status = ("git status" in normalized or "statut git" in normalized)
        if wants_git_status and self._tool_available("terminal.git_status"):
            return RoutePlan(
                intent=RouteIntent.GIT_STATUS,
                tool_name="terminal.git_status",
                arguments={},
                reason="Explicit request for read-only WORLDai git status",
                memory_records_considered=memory_count,
            )

        fixed_repository_tests = (
            (
                ("test terminal", "terminal test"),
                "core-tools/tests/test_terminal_tools.py",
                "terminal-tools",
            ),
            (
                ("test executor", "executor test"),
                "core-tools/tests/test_executor.py",
                "tool-executor",
            ),
            (
                ("test registry", "registry test"),
                "core-tools/tests/test_registry.py",
                "tool-registry",
            ),
            (
                ("test permissions", "permissions test"),
                "core-permissions/tests/test_permissions.py",
                "permission-engine",
            ),
            (
                ("test event bus", "event bus test"),
                "core-runtime/tests/test_event_bus.py",
                "event-bus",
            ),
            (
                ("test core runtime", "runtime test"),
                "core-runtime/tests/test_runtime.py",
                "core-runtime",
            ),
            (
                ("test router", "router test"),
                "core-router/tests/test_router.py",
                "brain-router",
            ),
            (
                ("test planner", "planner test"),
                "core-router/tests/test_planner.py",
                "multi-step-planner",
            ),
            (
                ("test task runtime", "test persistent task runtime"),
                "core-orchestrator/tests/test_task_runtime.py",
                "persistent-task-runtime",
            ),
            (
                ("test approval transport", "test transport approbation"),
                "core-android/tests/test_approval_transport.py",
                "approval-transport",
            ),
            (
                ("test android tools", "android tools test"),
                "core-android/tests/test_android_tools.py",
                "android-tools",
            ),
            (
                ("test multi step", "multi step test"),
                "core-orchestrator/tests/test_multi_step.py",
                "multi-step-loop",
            ),
        )
        if self._tool_available("terminal.python_test"):
            for patterns, path, label in fixed_repository_tests:
                if any(pattern in normalized for pattern in patterns):
                    return RoutePlan(
                        intent=RouteIntent.RUN_REPOSITORY_TEST,
                        tool_name="terminal.python_test",
                        arguments={"path": path},
                        reason=(
                            "Explicit request to execute the fixed "
                            f"{label} repository test"
                        ),
                        memory_records_considered=memory_count,
                    )

        wants_project_find = (
            ("liste" in normalized or "list" in normalized or "find" in normalized)
            and ("fichier" in normalized or "file" in normalized)
            and "core-android" in normalized
        )
        if wants_project_find and self._tool_available("terminal.project_find"):
            return RoutePlan(
                intent=RouteIntent.PROJECT_FIND,
                tool_name="terminal.project_find",
                arguments={"path": "core-android", "maxdepth": 3, "type": "f"},
                reason="Explicit request to list files inside the CORE Android project tree",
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
