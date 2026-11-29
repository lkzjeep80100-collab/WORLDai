from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable
import json
import os
import re
from urllib.request import Request, urlopen

from planner import WorkflowIntent, WorkflowPlan, WorkflowStep
from registry import ToolNotFound
from router import BrainRouter, RouteIntent, RoutePlan

CompleteFn = Callable[[str], str]

VALID_NON_TOOL_INTENTS = {"UNSUPPORTED"}


def _post_ollama_generate(
    base_url: str,
    model: str,
    prompt: str,
    *,
    timeout_seconds: float,
) -> str:
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
    }
    request = Request(
        f"{base_url}/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            body = json.loads(response.read().decode("utf-8"))
    except Exception:
        return ""
    return str(body.get("response", ""))


@dataclass(frozen=True)
class ModelRouteProposal:
    raw_response: str
    plan: RoutePlan | None
    rejected_reason: str | None


class OllamaBrain:
    """Optional model-backed routing layer for CORE.

    Contract (inherited from BrainRouter v0.1 and preserved here):

    - The model never invents actions: only a known ``RouteIntent`` bound to a
      registered tool is accepted. Anything else degrades to ``None``.
    - The model never bypasses the permission engine: a proposal is a
      ``RoutePlan`` that still flows through PLAN/ASK/Permission/Audit.
    - Unavailable or misbehaving model = graceful degradation, never an error
      that interrupts the CORE loop.
    """

    def __init__(
        self,
        registry: Any,
        *,
        base_url: str | None = None,
        model: str | None = None,
        complete: CompleteFn | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.registry = registry
        self.base_url = (
            base_url
            or os.environ.get("CORE_OLLAMA_URL", "http://127.0.0.1:11434")
        ).rstrip("/")
        self.model = model or os.environ.get("CORE_OLLAMA_MODEL", "llama3.2")
        self.timeout_seconds = timeout_seconds
        self._complete = complete or self._ollama_complete

    def _ollama_complete(self, prompt: str) -> str:
        return _post_ollama_generate(
            self.base_url,
            self.model,
            prompt,
            timeout_seconds=self.timeout_seconds,
        )

    def _prompt(self, message: str) -> str:
        tool_names = sorted(
            definition.name for definition in self.registry.list()
        )
        intent_names = ", ".join(
            intent.value for intent in RouteIntent if intent is not RouteIntent.UNSUPPORTED
        )
        return (
            "You are the routing brain of CORE, a local autonomous agent. "
            "Classify the user message into exactly one intent from this list:\n"
            f"{intent_names}\n\n"
            "You may only reference tools from this registered list:\n"
            f"{', '.join(tool_names)}\n\n"
            "Answer with a single JSON object and nothing else:\n"
            '{"intent": "<intent name>", "tool_name": "<registered tool name or null>", '
            '"arguments": {}}\n\n'
            "If no intent fits the message, answer "
            '{"intent": "UNSUPPORTED", "tool_name": null, "arguments": {}}. '
            "Never invent tools, intents or actions.\n\n"
            f"User message: {message}"
        )

    def _parse(self, raw: str) -> dict[str, Any] | None:
        if not raw or not raw.strip():
            return None
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict):
            return None
        return data

    def _tool_available(self, name: str) -> bool:
        try:
            self.registry.get(name)
            return True
        except ToolNotFound:
            return False

    def propose(
        self,
        message: str,
        *,
        memory_context: Iterable[Any] = (),
        deterministic: BrainRouter | None = None,
    ) -> ModelRouteProposal:
        raw = self._complete(self._prompt(message))
        data = self._parse(raw)

        if data is None:
            return ModelRouteProposal(
                raw_response=raw,
                plan=None,
                rejected_reason="model response absent or not parseable JSON",
            )

        intent_name = str(data.get("intent", "")).strip()
        tool_name = data.get("tool_name")
        arguments = data.get("arguments", {})
        if not isinstance(arguments, dict):
            arguments = {}

        if intent_name not in RouteIntent.__members__:
            return ModelRouteProposal(
                raw_response=raw,
                plan=None,
                rejected_reason=f"unknown intent proposed: {intent_name!r}",
            )

        if intent_name == "UNSUPPORTED":
            return ModelRouteProposal(
                raw_response=raw,
                plan=None,
                rejected_reason="model declared the message unsupported",
            )

        if not isinstance(tool_name, str) or not self._tool_available(tool_name):
            return ModelRouteProposal(
                raw_response=raw,
                plan=None,
                rejected_reason=f"tool not registered: {tool_name!r}",
            )

        memory_count = sum(1 for _ in memory_context)
        plan = RoutePlan(
            intent=RouteIntent[intent_name],
            tool_name=tool_name,
            arguments=arguments,
            reason=(
                "Model-backed route proposal, bounded by the tool registry; "
                "still subject to the permission engine"
            ),
            memory_records_considered=memory_count,
        )
        return ModelRouteProposal(raw_response=raw, plan=plan, rejected_reason=None)

    def route(
        self,
        message: str,
        *,
        memory_context: Iterable[Any] = (),
        deterministic: BrainRouter,
    ) -> ModelRouteProposal:
        """Deterministic first, model as bounded fallback.

        Returns the deterministic plan when it matches; otherwise returns the
        model proposal (plan possibly None). The caller decides what to do with
        a None plan — the deterministic UNSUPPORTED plan stays the honest
        answer when the model cannot help.
        """
        deterministic_plan = deterministic.route(
            message, memory_context=memory_context
        )
        if deterministic_plan.intent is not RouteIntent.UNSUPPORTED:
            return ModelRouteProposal(
                raw_response="",
                plan=deterministic_plan,
                rejected_reason=None,
            )
        return self.propose(message, memory_context=memory_context)


@dataclass(frozen=True)
class ModelWorkflowProposal:
    raw_response: str
    plan: WorkflowPlan | None
    rejected_reason: str | None


class OllamaWorkflowPlanner:
    """Optional model-backed multi-step planner for CORE.

    Contract (mirrors OllamaBrain and preserves the workflow invariants):

    - The model may only chain registered tools; every proposed step is
      validated against the tool registry.
    - The model never sets risk: each step still crosses
      ToolExecutor -> PermissionEngine -> verifier -> audit -> memory.
    - Unavailable or misbehaving model = graceful degradation, never an error
      that interrupts the workflow loop.
    """

    def __init__(
        self,
        registry: Any,
        *,
        base_url: str | None = None,
        model: str | None = None,
        complete: CompleteFn | None = None,
        timeout_seconds: float = 30.0,
        max_steps: int = 8,
    ) -> None:
        self.registry = registry
        self.base_url = (
            base_url
            or os.environ.get("CORE_OLLAMA_URL", "http://127.0.0.1:11434")
        ).rstrip("/")
        self.model = model or os.environ.get("CORE_OLLAMA_MODEL", "llama3.2")
        self.timeout_seconds = timeout_seconds
        self.max_steps = max_steps
        self._complete = complete or self._ollama_complete

    def _ollama_complete(self, prompt: str) -> str:
        return _post_ollama_generate(
            self.base_url,
            self.model,
            prompt,
            timeout_seconds=self.timeout_seconds,
        )

    def _prompt(self, goal: str) -> str:
        tool_names = sorted(
            definition.name for definition in self.registry.list()
        )
        return (
            "You are the planning brain of CORE, a local autonomous agent. "
            "Decompose the user goal into a short sequence of registered tool "
            "calls that achieves it.\n\n"
            "You may only use tools from this registered list:\n"
            f"{', '.join(tool_names)}\n\n"
            "Answer with a single JSON object and nothing else:\n"
            '{"steps": [{"tool_name": "<registered tool name>", '
            '"arguments": {}, "purpose": "<short reason>"}]}\n\n'
            f"Rules: at most {self.max_steps} steps; only registered tools; "
            "never invent tools, arguments or actions; if the registered "
            "tools cannot achieve the goal, answer {\"steps\": []}.\n\n"
            f"User goal: {goal}"
        )

    def _parse_steps(self, raw: str) -> list[dict[str, Any]] | None:
        if not raw or not raw.strip():
            return None
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict) or not isinstance(
            data.get("steps"), list
        ):
            return None
        return data["steps"]

    def _tool_available(self, name: str) -> bool:
        try:
            self.registry.get(name)
            return True
        except ToolNotFound:
            return False

    def can_handle(self, goal: str) -> bool:
        return True

    def propose(
        self,
        goal: str,
        *,
        memory_context: Iterable[Any] = (),
    ) -> ModelWorkflowProposal:
        raw = self._complete(self._prompt(goal))
        steps_data = self._parse_steps(raw)

        if steps_data is None:
            return ModelWorkflowProposal(
                raw_response=raw,
                plan=None,
                rejected_reason="model response absent or not parseable JSON",
            )

        if not steps_data:
            return ModelWorkflowProposal(
                raw_response=raw,
                plan=None,
                rejected_reason=(
                    "model declared the goal unachievable with registered tools"
                ),
            )

        if len(steps_data) > self.max_steps:
            return ModelWorkflowProposal(
                raw_response=raw,
                plan=None,
                rejected_reason=(
                    f"model proposed {len(steps_data)} steps, exceeding the "
                    f"{self.max_steps}-step bound"
                ),
            )

        steps: list[WorkflowStep] = []
        for item in steps_data:
            if not isinstance(item, dict):
                return ModelWorkflowProposal(
                    raw_response=raw,
                    plan=None,
                    rejected_reason="model proposed a non-object step",
                )
            tool_name = item.get("tool_name")
            arguments = item.get("arguments", {})
            purpose = str(item.get("purpose", "")).strip()
            if not isinstance(tool_name, str) or not self._tool_available(
                tool_name
            ):
                return ModelWorkflowProposal(
                    raw_response=raw,
                    plan=None,
                    rejected_reason=f"tool not registered: {tool_name!r}",
                )
            if not isinstance(arguments, dict):
                arguments = {}
            steps.append(
                WorkflowStep(
                    tool_name=tool_name,
                    arguments=arguments,
                    purpose=purpose or tool_name,
                )
            )

        memory_count = sum(1 for _ in memory_context)
        plan = WorkflowPlan(
            intent=WorkflowIntent.LLM_GOAL,
            steps=tuple(steps),
            reason=(
                "Model-backed multi-step proposal, bounded by the tool "
                "registry; every step is still subject to the permission engine"
            ),
            memory_records_considered=memory_count,
        )
        return ModelWorkflowProposal(raw_response=raw, plan=plan, rejected_reason=None)
