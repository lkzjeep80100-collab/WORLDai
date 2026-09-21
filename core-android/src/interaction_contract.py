from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import hashlib
import json
import time


class InteractionContractError(RuntimeError):
    pass


@dataclass(frozen=True)
class InteractionState:
    channel: str
    package: str | None
    signature: str
    visible_text: tuple[str, ...]
    item_count: int
    raw: Any

    def as_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel,
            "package": self.package,
            "signature": self.signature,
            "visible_text": list(self.visible_text),
            "item_count": self.item_count,
            "raw": self.raw,
        }


def _signature(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _flatten_scalars(value: Any) -> list[str]:
    result: list[str] = []
    if isinstance(value, dict):
        for item in value.values():
            result.extend(_flatten_scalars(item))
    elif isinstance(value, list):
        for item in value:
            result.extend(_flatten_scalars(item))
    elif isinstance(value, (str, int, float, bool)):
        text = str(value).strip()
        if text:
            result.append(text)
    return result
def capture_package_state(controller, *, channel: str) -> InteractionState:
    package = controller.adb.current_package()
    payload = {"channel": channel, "package": package}
    return InteractionState(
        channel=channel,
        package=package,
        signature=_signature(payload),
        visible_text=(),
        item_count=0,
        raw=payload,
    )


def capture_state(controller, *, channel: str, expected_package: str) -> InteractionState:
    package = controller.assert_foreground(expected_package)

    if channel == "android":
        hierarchy = controller.inspect()
        visible = [
            node.as_dict()
            for node in hierarchy.nodes
            if node.enabled and (node.label or node.clickable)
        ]
        labels = tuple(
            node.label
            for node in hierarchy.nodes
            if node.enabled and node.label
        )
        return InteractionState(
            channel=channel,
            package=package,
            signature=_signature(visible),
            visible_text=labels,
            item_count=len(visible),
            raw=visible,
        )

    if channel == "browser":
        elements = controller.browser_dom_snapshot(
            expected_package=expected_package,
        )
        text = tuple(_flatten_scalars(elements))
        return InteractionState(
            channel=channel,
            package=package,
            signature=_signature(elements),
            visible_text=text,
            item_count=len(elements),
            raw=elements,
        )

    raise ValueError("channel must be android or browser")


def _text_matches(values: tuple[str, ...], wanted: str, *, exact: bool) -> bool:
    if exact:
        return any(item == wanted for item in values)
    needle = wanted.casefold()
    return any(needle in item.casefold() for item in values)


def evaluate_condition(
    state: InteractionState,
    condition: dict[str, Any],
    *,
    before: InteractionState | None = None,
) -> tuple[bool, str]:
    if not isinstance(condition, dict):
        raise ValueError("interaction condition must be an object")

    kind = condition.get("kind")
    if kind == "package_equals":
        value = condition.get("value")
        if not isinstance(value, str) or not value:
            raise ValueError("package_equals requires value")
        ok = state.package == value
        return ok, f"package={state.package!r} expected={value!r}"

    if kind in {"text_present", "text_absent"}:
        value = condition.get("value")
        if not isinstance(value, str) or not value:
            raise ValueError(f"{kind} requires value")
        exact = bool(condition.get("exact", False))
        present = _text_matches(state.visible_text, value, exact=exact)
        ok = present if kind == "text_present" else not present
        return ok, (
            f"text {value!r} "
            f"{'present' if present else 'absent'}"
        )

    if kind == "state_changed":
        if before is None:
            raise ValueError("state_changed requires prior state")
        ok = before.signature != state.signature or before.package != state.package
        return ok, (
            f"before={before.signature[:12]} after={state.signature[:12]} "
            f"package_before={before.package!r} package_after={state.package!r}"
        )

    raise ValueError(
        "condition kind must be package_equals, text_present, "
        "text_absent, or state_changed"
    )
def wait_for_condition(
    controller,
    *,
    channel: str,
    expected_package: str,
    condition: dict[str, Any],
    before: InteractionState | None = None,
    timeout_seconds: float = 2.5,
) -> tuple[InteractionState, bool, str]:
    deadline = time.monotonic() + max(0.1, min(float(timeout_seconds), 5.0))

    def observe_for_condition() -> InteractionState:
        if condition.get("kind") == "package_equals":
            return capture_package_state(controller, channel=channel)
        return capture_state(
            controller,
            channel=channel,
            expected_package=expected_package,
        )

    last_state = observe_for_condition()
    ok, detail = evaluate_condition(last_state, condition, before=before)
    while not ok and time.monotonic() < deadline:
        time.sleep(0.1)
        last_state = observe_for_condition()
        ok, detail = evaluate_condition(last_state, condition, before=before)
    return last_state, ok, detail


def perform_android_action(
    controller,
    *,
    expected_package: str,
    action: dict[str, Any],
) -> Any:
    kind = action.get("kind")

    if kind == "tap_text":
        text = action.get("text")
        if not isinstance(text, str) or not text:
            raise ValueError("tap_text requires text")
        return controller.tap_text(
            text,
            expected_package=expected_package,
            exact=bool(action.get("exact", True)),
        )

    if kind == "tap":
        return controller.tap(
            int(action["x"]),
            int(action["y"]),
            expected_package=expected_package,
        )

    if kind == "swipe":
        return controller.swipe(
            int(action["x1"]),
            int(action["y1"]),
            int(action["x2"]),
            int(action["y2"]),
            expected_package=expected_package,
            duration_ms=int(action.get("duration_ms", 300)),
        )

    if kind == "text":
        value = action.get("value")
        if not isinstance(value, str) or len(value) > 2000:
            raise ValueError("text requires a string up to 2000 chars")
        return controller.text(
            value,
            expected_package=expected_package,
        )

    if kind == "back":
        return controller.back(expected_package=expected_package)

    raise ValueError("unsupported android interaction action")
def perform_browser_action(
    controller,
    *,
    expected_package: str,
    action: dict[str, Any],
) -> Any:
    kind = action.get("kind")
    by = action.get("by")
    selector = action.get("selector")

    if kind == "dom_click":
        if by not in {"text", "id", "css"}:
            raise ValueError("dom_click requires by=text|id|css")
        if not isinstance(selector, str) or not selector:
            raise ValueError("dom_click requires selector")
        return controller.browser_dom_click(
            expected_package=expected_package,
            by=by,
            selector=selector,
        )

    if kind == "dom_fill":
        if by not in {"text", "id", "css"}:
            raise ValueError("dom_fill requires by=text|id|css")
        if not isinstance(selector, str) or not selector:
            raise ValueError("dom_fill requires selector")
        value = action.get("value")
        if not isinstance(value, str) or len(value) > 2000:
            raise ValueError("dom_fill requires value up to 2000 chars")
        return controller.browser_dom_fill(
            expected_package=expected_package,
            by=by,
            selector=selector,
            value=value,
        )

    if kind == "back":
        return controller.back(expected_package=expected_package)

    raise ValueError("unsupported browser interaction action")
