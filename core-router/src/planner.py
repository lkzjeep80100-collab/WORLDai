from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable
import unicodedata
import uuid

from registry import ToolRegistry, ToolNotFound


class WorkflowIntent(str, Enum):
    ANALYZE_PROJECT_GAPS = "ANALYZE_PROJECT_GAPS"
    INSPECT_ANDROID_SCREEN = "INSPECT_ANDROID_SCREEN"
    INTERACT_ANDROID_SCREEN = "INTERACT_ANDROID_SCREEN"
    TEST_ANDROID_SCREEN_INTERACTION = "TEST_ANDROID_SCREEN_INTERACTION"
    VERIFY_CORE_BROWSER_INTERACTION = "VERIFY_CORE_BROWSER_INTERACTION"
    ADAPTIVE_CORE_BROWSER_NAVIGATION = "ADAPTIVE_CORE_BROWSER_NAVIGATION"
    GOAL_CORE_BROWSER_NAVIGATION = "GOAL_CORE_BROWSER_NAVIGATION"
    LLM_GOAL = "LLM_GOAL"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass(frozen=True)
class WorkflowStep:
    tool_name: str
    arguments: dict[str, Any]
    purpose: str


@dataclass(frozen=True)
class WorkflowPlan:
    intent: WorkflowIntent
    steps: tuple[WorkflowStep, ...] = field(default_factory=tuple)
    reason: str = ""
    memory_records_considered: int = 0
    parameters: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @property
    def executable(self) -> bool:
        return bool(self.steps)


def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    without_marks = "".join(
        ch for ch in normalized if not unicodedata.combining(ch)
    )
    return " ".join(without_marks.lower().strip().split())


class MultiStepPlanner:
    """
    Deterministic adaptive planner.

    v0.2 keeps the grounded WORLDai gap-analysis workflow and adds one
    adaptive Android inspection workflow. The Android plan deliberately
    observes the current foreground package first, then derives the exact
    package-scoped screen observation step from that verified result.

    Unknown goals remain unsupported. Tool risk is never supplied here.
    """

    GAP_PATTERNS = (
        "analyse worldai",
        "analyse le projet worldai",
        "analyse l etat de worldai",
        "analyse l'etat de worldai",
        "dis moi ce qu il manque",
        "dis-moi ce qu il manque",
        "what is missing from worldai",
        "analyze worldai",
    )

    ANDROID_INSPECT_PATTERNS = (
        "observe mon telephone",
        "observe mon ecran",
        "regarde mon ecran",
        "inspecte android",
        "inspecte mon telephone",
        "inspect android",
        "look at my screen",
        "observe my phone",
    )

    ANDROID_ACTION_PREFIXES = (
        "appuie sur ",
        "clique sur ",
        "tape sur ",
        "tap ",
        "press ",
    )

    ANDROID_INTERACTION_TEST_PATTERNS = (
        "test interaction ecran",
        "teste interaction ecran",
        "test android screen interaction",
        "test screen interaction",
    )

    CORE_BROWSER_MISSION_PATTERNS = (
        "test mission interaction core browser",
        "teste mission interaction core browser",
        "verify core browser interaction mission",
    )

    CORE_BROWSER_ADAPTIVE_PATTERNS = (
        "test mission adaptive core browser",
        "teste mission adaptive core browser",
        "mission adaptive core browser",
        "adaptive core browser mission",
    )

    CORE_BROWSER_GOAL_PATTERNS = (
        "test mission objectif core browser",
        "teste mission objectif core browser",
        "mission objectif core browser",
        "goal core browser mission",
    )

    TERMINAL_BROWSER_LABELS = (
        "termine",
        "terminé",
        "done",
        "success",
        "succes",
        "succès",
        "complete",
        "completed",
    )

    SAFE_BROWSER_LABELS = (
        "continuer",
        "continue",
        "suivant",
        "next",
        "plus tard",
        "not now",
        "fermer",
        "close",
        "commencer",
        "start",
        "begin",
        "reessayer",
        "réessayer",
        "retry",
        "try again",
        "ignorer",
        "skip",
        "passer",
        "annuler",
        "cancel",
        "retour",
        "back",
        "precedent",
        "précédent",
        "previous",
        "voir plus",
        "show more",
        "details",
        "détails",
        "developper",
        "développer",
        "expand",
        "reduire",
        "réduire",
        "collapse",
        "actualiser",
        "refresh",
        "accueil",
        "home",
        "menu",
    )

    BLOCKED_BROWSER_TOKENS = (
        "payer",
        "payment",
        "pay",
        "acheter",
        "buy",
        "commander",
        "order",
        "reclamer",
        "claim",
        "retirer",
        "withdraw",
        "vendre",
        "sell",
        "envoyer",
        "send",
        "publier",
        "publish",
        "supprimer",
        "delete",
        "connexion",
        "login",
        "sign in",
        "autoriser",
        "allow",
        "accepter",
        "accept",
    )

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def _require_tools(self, names: tuple[str, ...]) -> bool:
        try:
            for name in names:
                self.registry.get(name)
        except ToolNotFound:
            return False
        return True

    @classmethod
    def _safe_browser_candidate(
        cls,
        observation: dict[str, Any],
    ) -> str | None:
        raw = observation.get("raw")
        if not isinstance(raw, list):
            return None

        matches: dict[str, list[str]] = {
            label: [] for label in cls.SAFE_BROWSER_LABELS
        }
        for element in raw:
            if not isinstance(element, dict):
                continue
            if element.get("disabled") is True:
                continue
            tag = str(element.get("tag") or "").lower()
            role = str(element.get("role") or "").lower()
            if tag not in {"button", "a", "input"} and role != "button":
                continue
            labels = (
                element.get("text"),
                element.get("aria_label"),
            )
            for value in labels:
                if not isinstance(value, str) or not value.strip():
                    continue
                normalized = _normalize(value)
                if any(
                    token in normalized
                    for token in cls.BLOCKED_BROWSER_TOKENS
                ):
                    continue
                for safe in cls.SAFE_BROWSER_LABELS:
                    if normalized == _normalize(safe):
                        matches[safe].append(value.strip())

        for safe in cls.SAFE_BROWSER_LABELS:
            values = matches[safe]
            if len(values) == 1:
                return values[0]
        return None

    @classmethod
    def _browser_objective_reached(
        cls,
        observation: dict[str, Any],
        labels: Iterable[str],
    ) -> str | None:
        raw = observation.get("raw")
        if not isinstance(raw, list):
            return None
        wanted = {_normalize(item) for item in labels}
        for element in raw:
            if not isinstance(element, dict):
                continue
            for value in (
                element.get("text"),
                element.get("aria_label"),
            ):
                if not isinstance(value, str) or not value.strip():
                    continue
                if _normalize(value) in wanted:
                    return value.strip()
        return None

    @classmethod
    def _tap_target(cls, message: str) -> str | None:
        stripped = message.strip()
        for left, right in (("«", "»"), ('"', '"')):
            start = stripped.find(left)
            if start >= 0:
                end = stripped.find(right, start + 1)
                if end > start + 1:
                    target = stripped[start + 1:end].strip()
                    if 1 <= len(target) <= 120:
                        return target

        lowered = stripped.lower()
        for prefix in cls.ANDROID_ACTION_PREFIXES:
            index = lowered.find(prefix)
            if index >= 0:
                target = stripped[index + len(prefix):].strip(" .!?")
                if 1 <= len(target) <= 120:
                    return target
        return None

    def _intent_for(self, message: str) -> WorkflowIntent:
        normalized = _normalize(message)

        wants_analysis = (
            "worldai" in normalized
            and (
                "analyse" in normalized
                or "analyze" in normalized
                or "manque" in normalized
                or "missing" in normalized
            )
        )
        if wants_analysis or any(
            pattern in normalized for pattern in self.GAP_PATTERNS
        ):
            return WorkflowIntent.ANALYZE_PROJECT_GAPS

        if any(
            pattern in normalized
            for pattern in self.CORE_BROWSER_GOAL_PATTERNS
        ):
            return WorkflowIntent.GOAL_CORE_BROWSER_NAVIGATION

        if any(
            pattern in normalized
            for pattern in self.CORE_BROWSER_ADAPTIVE_PATTERNS
        ):
            return WorkflowIntent.ADAPTIVE_CORE_BROWSER_NAVIGATION

        if any(
            pattern in normalized
            for pattern in self.CORE_BROWSER_MISSION_PATTERNS
        ):
            return WorkflowIntent.VERIFY_CORE_BROWSER_INTERACTION

        if any(
            pattern in normalized
            for pattern in self.ANDROID_INTERACTION_TEST_PATTERNS
        ):
            return WorkflowIntent.TEST_ANDROID_SCREEN_INTERACTION

        if self._tap_target(message) is not None:
            return WorkflowIntent.INTERACT_ANDROID_SCREEN

        if any(
            pattern in normalized
            for pattern in self.ANDROID_INSPECT_PATTERNS
        ):
            return WorkflowIntent.INSPECT_ANDROID_SCREEN

        return WorkflowIntent.UNSUPPORTED

    def can_handle(self, message: str) -> bool:
        if not isinstance(message, str) or not message.strip():
            return False
        return self._intent_for(message) != WorkflowIntent.UNSUPPORTED

    def plan(
        self,
        message: str,
        *,
        memory_context: Iterable[Any] = (),
    ) -> WorkflowPlan:
        intent = self._intent_for(message)
        memory_count = sum(1 for _ in memory_context)

        if intent == WorkflowIntent.UNSUPPORTED:
            return WorkflowPlan(
                intent=WorkflowIntent.UNSUPPORTED,
                reason="No deterministic multi-step workflow matches this goal",
                memory_records_considered=memory_count,
            )

        if intent == WorkflowIntent.ANALYZE_PROJECT_GAPS:
            required = ("project.status", "file.read")
            if not self._require_tools(required):
                return WorkflowPlan(
                    intent=WorkflowIntent.UNSUPPORTED,
                    reason="Required registered tools are unavailable",
                    memory_records_considered=memory_count,
                )

            steps = (
                WorkflowStep(
                    tool_name="project.status",
                    arguments={},
                    purpose="Inspect the actual WORLDai project organ state",
                ),
                WorkflowStep(
                    tool_name="file.read",
                    arguments={"path": "docs/CORE_STATE.md"},
                    purpose="Read the current operational implementation state",
                ),
                WorkflowStep(
                    tool_name="file.read",
                    arguments={
                        "path": "docs/canonical-spec/05_CORE_ARCHITECTURE.md"
                    },
                    purpose="Read the canonical architecture target",
                ),
            )
            return WorkflowPlan(
                intent=intent,
                steps=steps,
                reason=(
                    "Goal requires multiple observations before a grounded "
                    "project-gap conclusion"
                ),
                memory_records_considered=memory_count,
            )

        if intent == WorkflowIntent.GOAL_CORE_BROWSER_NAVIGATION:
            required = (
                "interaction.open",
                "interaction.observe",
                "interaction.perform",
            )
            if not self._require_tools(required):
                return WorkflowPlan(
                    intent=WorkflowIntent.UNSUPPORTED,
                    reason="Required goal-navigation tools are unavailable",
                    memory_records_considered=memory_count,
                )
            package = "ai.world.core"
            return WorkflowPlan(
                intent=intent,
                steps=(
                    WorkflowStep(
                        tool_name="interaction.open",
                        arguments={
                            "kind": "browser",
                            "expected_package": package,
                        },
                        purpose="Bring CORE Browser to foreground",
                    ),
                    WorkflowStep(
                        tool_name="interaction.observe",
                        arguments={
                            "channel": "browser",
                            "expected_package": package,
                            "cycle": 0,
                            "settle_ms": 1200,
                            "ensure_foreground": True,
                        },
                        purpose="Observe the first goal-directed browser state",
                    ),
                ),
                reason=(
                    "v0.17 multi-page goal navigation with a fixed verified "
                    "completion-marker objective"
                ),
                memory_records_considered=memory_count,
                parameters={
                    "expected_package": package,
                    "max_cycles": 7,
                    "max_scrolls": 2,
                    "objective_id": "completion_marker",
                    "terminal_labels": list(self.TERMINAL_BROWSER_LABELS),
                    "safe_labels": list(self.SAFE_BROWSER_LABELS),
                    "extended_reversible_policy": True,
                    "goal_interaction_mission": True,
                },
            )

        if intent == WorkflowIntent.ADAPTIVE_CORE_BROWSER_NAVIGATION:
            required = (
                "interaction.open",
                "interaction.observe",
                "interaction.perform",
            )
            if not self._require_tools(required):
                return WorkflowPlan(
                    intent=WorkflowIntent.UNSUPPORTED,
                    reason="Required adaptive interaction tools are unavailable",
                    memory_records_considered=memory_count,
                )
            package = "ai.world.core"
            return WorkflowPlan(
                intent=intent,
                steps=(
                    WorkflowStep(
                        tool_name="interaction.open",
                        arguments={
                            "kind": "browser",
                            "expected_package": package,
                        },
                        purpose="Bring CORE Browser to foreground",
                    ),
                    WorkflowStep(
                        tool_name="interaction.observe",
                        arguments={
                            "channel": "browser",
                            "expected_package": package,
                            "cycle": 0,
                            "settle_ms": 1200,
                            "ensure_foreground": True,
                        },
                        purpose="Observe the first adaptive browser state",
                    ),
                ),
                reason=(
                    "v0.16 bounded adaptive browser navigation with exact "
                    "safe-label selection and durable verification"
                ),
                memory_records_considered=memory_count,
                parameters={
                    "expected_package": package,
                    "max_cycles": 5,
                    "max_scrolls": 2,
                    "safe_labels": list(self.SAFE_BROWSER_LABELS),
                    "extended_reversible_policy": True,
                    "adaptive_interaction_mission": True,
                },
            )

        if intent == WorkflowIntent.VERIFY_CORE_BROWSER_INTERACTION:
            required = (
                "interaction.open",
                "interaction.observe",
                "interaction.perform",
            )
            if not self._require_tools(required):
                return WorkflowPlan(
                    intent=WorkflowIntent.UNSUPPORTED,
                    reason="Required verified interaction tools are unavailable",
                    memory_records_considered=memory_count,
                )
            package = "ai.world.core"
            return WorkflowPlan(
                intent=intent,
                steps=(
                    WorkflowStep(
                        tool_name="interaction.open",
                        arguments={
                            "kind": "browser",
                            "expected_package": package,
                        },
                        purpose="Bring the bounded CORE Browser to foreground",
                    ),
                    WorkflowStep(
                        tool_name="interaction.observe",
                        arguments={
                            "channel": "browser",
                            "expected_package": package,
                        },
                        purpose="Capture the pre-action CORE Browser DOM state",
                    ),
                    WorkflowStep(
                        tool_name="interaction.perform",
                        arguments={
                            "channel": "android",
                            "expected_package": package,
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
                                "value": package,
                            },
                            "timeout_seconds": 1.0,
                        },
                        purpose=(
                            "Perform one reversible micro-swipe and verify "
                            "foreground atomically in the native bridge"
                        ),
                    ),
                    WorkflowStep(
                        tool_name="interaction.observe",
                        arguments={
                            "channel": "browser",
                            "expected_package": package,
                        },
                        purpose="Capture the post-action CORE Browser DOM state",
                    ),
                ),
                reason=(
                    "v0.15 durable interaction mission: open, observe, "
                    "perform one bounded action, then observe again"
                ),
                memory_records_considered=memory_count,
                parameters={
                    "expected_package": package,
                    "durable_interaction_mission": True,
                },
            )

        if intent == WorkflowIntent.TEST_ANDROID_SCREEN_INTERACTION:
            required = (
                "android.app.open",
                "android.foreground.package",
                "android.ui.inspect",
                "android.ui.action",
            )
            if not self._require_tools(required):
                return WorkflowPlan(
                    intent=WorkflowIntent.UNSUPPORTED,
                    reason="Required Android interaction test tools are unavailable",
                    memory_records_considered=memory_count,
                )
            return WorkflowPlan(
                intent=intent,
                steps=(
                    WorkflowStep(
                        tool_name="android.app.open",
                        arguments={"package": "com.android.settings"},
                        purpose=(
                            "Open Android Settings as a harmless deterministic "
                            "screen-interaction fixture"
                        ),
                    ),
                    WorkflowStep(
                        tool_name="android.foreground.package",
                        arguments={},
                        purpose=(
                            "Verify Settings is foreground before inspecting "
                            "and interacting with it"
                        ),
                    ),
                ),
                reason=(
                    "The interaction smoke test opens Settings, discovers a "
                    "unique visible node, and taps it through the same "
                    "permission boundary as normal screen actions"
                ),
                memory_records_considered=memory_count,
                parameters={
                    "target": "À propos du téléphone",
                    "fixture_package": "com.android.settings",
                },
            )

        if intent == WorkflowIntent.INTERACT_ANDROID_SCREEN:
            required = (
                "android.foreground.package",
                "android.ui.inspect",
                "android.ui.action",
            )
            if not self._require_tools(required):
                return WorkflowPlan(
                    intent=WorkflowIntent.UNSUPPORTED,
                    reason="Required Android interaction tools are unavailable",
                    memory_records_considered=memory_count,
                )
            target = self._tap_target(message)
            if target is None:
                return WorkflowPlan(
                    intent=WorkflowIntent.UNSUPPORTED,
                    reason="No bounded Android tap target was found",
                    memory_records_considered=memory_count,
                )
            return WorkflowPlan(
                intent=intent,
                steps=(
                    WorkflowStep(
                        tool_name="android.foreground.package",
                        arguments={},
                        purpose=(
                            "Discover the actual foreground package before "
                            "screen interaction"
                        ),
                    ),
                ),
                reason=(
                    "Screen interaction is derived from a verified visible "
                    "node and remains scoped to the foreground package"
                ),
                memory_records_considered=memory_count,
                parameters={"target": target},
            )

        required = (
            "android.foreground.package",
            "android.screen.observe",
        )
        if not self._require_tools(required):
            return WorkflowPlan(
                intent=WorkflowIntent.UNSUPPORTED,
                reason="Required Android observation tools are unavailable",
                memory_records_considered=memory_count,
            )

        return WorkflowPlan(
            intent=intent,
            steps=(
                WorkflowStep(
                    tool_name="android.foreground.package",
                    arguments={},
                    purpose=(
                        "Observe the foreground package before deriving any "
                        "package-scoped Android observation"
                    ),
                ),
            ),
            reason=(
                "Android observation must first discover the actual "
                "foreground package, then adapt the next step to that "
                "verified package under the Permission Engine"
            ),
            memory_records_considered=memory_count,
        )

    def continue_plan(
        self,
        plan: WorkflowPlan,
        completed: Iterable[dict[str, Any]],
    ) -> tuple[WorkflowStep, ...]:
        """
        Derive additional steps only from verified completed tool outputs.

        This is intentionally narrow: no model-generated tool names and no
        caller-provided risk or permission scope.
        """
        items = list(completed)

        if plan.intent == WorkflowIntent.GOAL_CORE_BROWSER_NAVIGATION:
            observations = [
                item.get("output")
                for item in items
                if item.get("tool") == "interaction.observe"
                and isinstance(item.get("output"), dict)
            ]
            actions = [
                item.get("output")
                for item in items
                if item.get("tool") == "interaction.perform"
                and isinstance(item.get("output"), dict)
            ]
            max_cycles = int(plan.parameters.get("max_cycles", 7))
            max_scrolls = int(plan.parameters.get("max_scrolls", 2))
            scrolls = [
                item for item in actions
                if item.get("action_kind") == "swipe"
            ]
            terminal_labels = plan.parameters.get("terminal_labels") or ()
            if not observations:
                return ()
            if self._browser_objective_reached(
                observations[-1],
                terminal_labels,
            ):
                return ()
            if len(actions) >= max_cycles:
                return ()

            if len(observations) <= len(actions):
                cycle = len(actions)
                return (
                    WorkflowStep(
                        tool_name="interaction.observe",
                        arguments={
                            "channel": "browser",
                            "expected_package": "ai.world.core",
                            "cycle": cycle,
                            "settle_ms": 900,
                            "ensure_foreground": True,
                        },
                        purpose=(
                            f"Observe browser state after goal cycle {cycle}"
                        ),
                    ),
                )

            latest = observations[-1]
            if (
                len(observations) >= 2
                and actions
                and observations[-1].get("signature")
                == observations[-2].get("signature")
            ):
                return ()

            candidate = self._safe_browser_candidate(latest)
            raw = latest.get("raw")
            if candidate is None:
                if isinstance(raw, list) and not raw and len(observations) < 2:
                    return (
                        WorkflowStep(
                            tool_name="interaction.observe",
                            arguments={
                                "channel": "browser",
                                "expected_package": "ai.world.core",
                                "cycle": len(observations),
                                "settle_ms": 1500,
                            "ensure_foreground": True,
                            },
                            purpose=(
                                "Re-observe once because the goal page DOM "
                                "was still empty"
                            ),
                        ),
                    )
                if len(scrolls) < max_scrolls:
                    cycle = len(actions) + 1
                    return (
                        WorkflowStep(
                            tool_name="interaction.perform",
                            arguments={
                                "channel": "android",
                                "expected_package": "ai.world.core",
                                "action": {
                                    "kind": "swipe",
                                    "x1": 500,
                                    "y1": 1350,
                                    "x2": 500,
                                    "y2": 850,
                                    "duration_ms": 250,
                                },
                                "ensure_foreground": True,
                                "postcondition": {
                                    "kind": "native_action_ok",
                                },
                                "timeout_seconds": 1.0,
                                "cycle": cycle,
                            },
                            purpose=(
                                f"Goal cycle {cycle}: bounded exploratory "
                                "micro-scroll inside CORE Browser"
                            ),
                        ),
                    )
                return ()

            cycle = len(actions) + 1
            return (
                WorkflowStep(
                    tool_name="interaction.perform",
                    arguments={
                        "channel": "browser",
                        "expected_package": "ai.world.core",
                        "action": {
                            "kind": "dom_click",
                            "by": "text",
                            "selector": candidate,
                        },
                        "ensure_foreground": True,
                        "postcondition": {
                            "kind": "native_package_equals",
                            "value": "ai.world.core",
                        },
                        "timeout_seconds": 1.0,
                        "cycle": cycle,
                    },
                    purpose=(
                        f"Goal cycle {cycle}: follow the unique allowlisted "
                        f"navigation control {candidate!r}"
                    ),
                ),
            )

        if plan.intent == WorkflowIntent.ADAPTIVE_CORE_BROWSER_NAVIGATION:
            observations = [
                item.get("output")
                for item in items
                if item.get("tool") == "interaction.observe"
                and isinstance(item.get("output"), dict)
            ]
            actions = [
                item.get("output")
                for item in items
                if item.get("tool") == "interaction.perform"
                and isinstance(item.get("output"), dict)
            ]
            max_cycles = int(plan.parameters.get("max_cycles", 5))
            max_scrolls = int(plan.parameters.get("max_scrolls", 2))
            scrolls = [
                item for item in actions
                if item.get("action_kind") == "swipe"
            ]
            if not observations:
                return ()
            if len(actions) >= max_cycles:
                return ()

            if len(observations) <= len(actions):
                cycle = len(actions)
                return (
                    WorkflowStep(
                        tool_name="interaction.observe",
                        arguments={
                            "channel": "browser",
                            "expected_package": "ai.world.core",
                            "cycle": cycle,
                            "settle_ms": 900,
                            "ensure_foreground": True,
                        },
                        purpose=(
                            f"Observe browser state after adaptive cycle {cycle}"
                        ),
                    ),
                )

            latest = observations[-1]
            if (
                len(observations) >= 2
                and actions
                and observations[-1].get("signature")
                == observations[-2].get("signature")
            ):
                return ()

            candidate = self._safe_browser_candidate(latest)
            raw = latest.get("raw")
            if candidate is None:
                if isinstance(raw, list) and not raw and len(observations) < 2:
                    return (
                        WorkflowStep(
                            tool_name="interaction.observe",
                            arguments={
                                "channel": "browser",
                                "expected_package": "ai.world.core",
                                "cycle": len(observations),
                                "settle_ms": 1500,
                            "ensure_foreground": True,
                            },
                            purpose=(
                                "Re-observe once because the browser DOM "
                                "was still empty"
                            ),
                        ),
                    )
                if len(scrolls) < max_scrolls:
                    cycle = len(actions) + 1
                    return (
                        WorkflowStep(
                            tool_name="interaction.perform",
                            arguments={
                                "channel": "android",
                                "expected_package": "ai.world.core",
                                "action": {
                                    "kind": "swipe",
                                    "x1": 500,
                                    "y1": 1350,
                                    "x2": 500,
                                    "y2": 850,
                                    "duration_ms": 250,
                                },
                                "ensure_foreground": True,
                                "postcondition": {
                                    "kind": "native_action_ok",
                                },
                                "timeout_seconds": 1.0,
                                "cycle": cycle,
                            },
                            purpose=(
                                f"Adaptive cycle {cycle}: bounded exploratory "
                                "micro-scroll inside CORE Browser"
                            ),
                        ),
                    )
                return ()

            cycle = len(actions) + 1
            return (
                WorkflowStep(
                    tool_name="interaction.perform",
                    arguments={
                        "channel": "browser",
                        "expected_package": "ai.world.core",
                        "action": {
                            "kind": "dom_click",
                            "by": "text",
                            "selector": candidate,
                        },
                        "ensure_foreground": True,
                        "postcondition": {
                            "kind": "native_package_equals",
                            "value": "ai.world.core",
                        },
                        "timeout_seconds": 1.0,
                        "cycle": cycle,
                    },
                    purpose=(
                        f"Adaptive cycle {cycle}: click the unique "
                        f"allowlisted navigation control {candidate!r}"
                    ),
                ),
            )

        foreground = next(
            (
                item.get("output")
                for item in items
                if item.get("tool") == "android.foreground.package"
            ),
            None,
        )
        package = (
            foreground.get("package")
            if isinstance(foreground, dict)
            else None
        )
        if not isinstance(package, str) or not package:
            return ()

        if plan.intent == WorkflowIntent.INSPECT_ANDROID_SCREEN:
            if any(
                item.get("tool") == "android.screen.observe"
                for item in items
            ):
                return ()
            return (
                WorkflowStep(
                    tool_name="android.screen.observe",
                    arguments={
                        "expected_package": package,
                        "label": "runtime-v02-adaptive",
                    },
                    purpose=(
                        "Capture the verified foreground package under an exact "
                        "package-scoped signed permission"
                    ),
                ),
            )

        if plan.intent not in {
            WorkflowIntent.INTERACT_ANDROID_SCREEN,
            WorkflowIntent.TEST_ANDROID_SCREEN_INTERACTION,
        }:
            return ()

        if plan.intent == WorkflowIntent.TEST_ANDROID_SCREEN_INTERACTION:
            fixture = plan.parameters.get("fixture_package")
            if package != fixture:
                return ()

        if any(
            item.get("tool") == "android.ui.action"
            for item in items
        ):
            return ()

        inspected = next(
            (
                item.get("output")
                for item in items
                if item.get("tool") == "android.ui.inspect"
            ),
            None,
        )
        if inspected is None:
            return (
                WorkflowStep(
                    tool_name="android.ui.inspect",
                    arguments={"expected_package": package},
                    purpose=(
                        "Inspect visible enabled nodes before deriving a "
                        "single bounded screen action"
                    ),
                ),
            )

        if not isinstance(inspected, dict):
            return ()
        visible = inspected.get("visible")
        if not isinstance(visible, list):
            return ()

        target = plan.parameters.get("target")
        if not isinstance(target, str) or not target:
            return ()
        wanted = _normalize(target)

        matches: list[dict[str, Any]] = []
        for node in visible:
            if not isinstance(node, dict):
                continue
            labels = (
                node.get("text"),
                node.get("content_desc"),
            )
            if any(
                isinstance(label, str)
                and label
                and _normalize(label) == wanted
                for label in labels
            ):
                matches.append(node)

        if len(matches) != 1:
            return ()
        bounds = matches[0].get("bounds")
        center = bounds.get("center") if isinstance(bounds, dict) else None
        if (
            not isinstance(center, list)
            or len(center) != 2
            or not all(isinstance(value, int) for value in center)
        ):
            return ()

        return (
            WorkflowStep(
                tool_name="android.ui.action",
                arguments={
                    "kind": "tap",
                    "expected_package": package,
                    "x": center[0],
                    "y": center[1],
                },
                purpose=(
                    f"Tap the unique visible node matching {target!r} inside "
                    "the verified foreground package"
                ),
            ),
        )
