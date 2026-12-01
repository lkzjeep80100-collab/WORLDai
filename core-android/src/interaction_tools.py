from __future__ import annotations

from pathlib import Path
from typing import Any
import time

from founder_mode import allowed_android_packages
from interaction_contract import (
    capture_package_state,
    capture_state,
    evaluate_condition,
    perform_android_action,
    perform_browser_action,
    wait_for_condition,
)
from permissions import RiskLevel
from registry import ToolDefinition, ToolRegistry
from verification import VerificationResult


INTERACTION_SERVICE = "core-interaction"
INTERACTION_OBSERVE_SCOPE = "observe-v2"
INTERACTION_ACTION_SCOPE = "interactive-v2"
INTERACTION_OPEN_SCOPE = "open-v2"


def _package(args: dict[str, Any]) -> str:
    package = args.get("expected_package")
    if not isinstance(package, str) or not package:
        raise ValueError("expected_package is required")
    return package


def register_interaction_tools(
    registry: ToolRegistry,
    controller,
    project_root: str | Path,
) -> None:
    def _assert_package_allowed(package: str) -> None:
        allowed = allowed_android_packages(project_root)
        if package not in allowed:
            raise ValueError(
                "Android package is not in the founder allowlist: "
                f"{package}"
            )
    def observe(args: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "channel",
            "expected_package",
            "cycle",
            "settle_ms",
            "ensure_foreground",
        }
        unknown = set(args) - allowed
        if unknown:
            raise ValueError(
                f"unsupported interaction.observe fields: {sorted(unknown)}"
            )
        if not {"channel", "expected_package"} <= set(args):
            raise ValueError(
                "interaction.observe requires channel and expected_package"
            )
        channel = args["channel"]
        if channel not in {"android", "browser"}:
            raise ValueError("channel must be android or browser")
        package = _package(args)
        if bool(args.get("ensure_foreground", False)):
            if package != "ai.world.core":
                raise ValueError(
                    "observe ensure_foreground is restricted to CORE Browser"
                )
            controller.launch_browser(None)
            deadline = time.monotonic() + 2.0
            current = controller.adb.current_package()
            while current != package and time.monotonic() < deadline:
                time.sleep(0.05)
                current = controller.adb.current_package()
            if current != package:
                raise ValueError(
                    "CORE Browser did not become foreground before observation"
                )
        settle_ms = int(args.get("settle_ms", 0))
        if settle_ms < 0 or settle_ms > 2000:
            raise ValueError("settle_ms must be between 0 and 2000")
        if settle_ms:
            time.sleep(settle_ms / 1000.0)
        return capture_state(
            controller,
            channel=channel,
            expected_package=package,
        ).as_dict()

    registry.register(ToolDefinition(
        name="interaction.observe",
        description=(
            "Capture one verified Android UI or CORE Browser DOM state "
            "inside an exact foreground package."
        ),
        risk=RiskLevel.MODERATE_EXTERNAL,
        affected_systems=("Android", "CORE interaction"),
        permission_context=lambda args: {
            "service": INTERACTION_SERVICE,
            "destination": args.get("expected_package"),
            "permission_scope": INTERACTION_OBSERVE_SCOPE,
        },
        handler=observe,
        verifier=lambda args, result: VerificationResult(
            ok=(
                isinstance(result, dict)
                and result.get("channel") == args.get("channel")
                and result.get("package") == args.get("expected_package")
                and len(result.get("signature", "")) == 64
                and isinstance(result.get("item_count"), int)
            ),
            detail="Verified interaction state captured",
        ),
    ))
    def open_target(args: dict[str, Any]) -> dict[str, Any]:
        kind = args.get("kind")
        if kind == "package":
            if set(args) != {"kind", "target_package"}:
                raise ValueError(
                    "package open requires kind and target_package"
                )
            package = args["target_package"]
            if not isinstance(package, str) or not package:
                raise ValueError("target_package must be non-empty")
            _assert_package_allowed(package)
            before = controller.adb.current_package()
            controller.launch_package(package)
            deadline = time.monotonic() + 4.0
            after = controller.adb.current_package()
            while after != package and time.monotonic() < deadline:
                time.sleep(0.1)
                after = controller.adb.current_package()
            return {
                "kind": kind,
                "before_package": before,
                "target_package": package,
                "after_package": after,
            }

        if kind == "browser":
            allowed = {"kind", "expected_package", "url"}
            if set(args) - allowed:
                raise ValueError("unsupported browser open arguments")
            package = _package(args)
            url = args.get("url")
            if url is not None and (
                not isinstance(url, str)
                or not url
                or len(url) > 2048
            ):
                raise ValueError("url must be 1..2048 chars")
            before = controller.adb.current_package()
            controller.launch_browser(url)
            deadline = time.monotonic() + 4.0
            after = controller.adb.current_package()
            while after != package and time.monotonic() < deadline:
                time.sleep(0.1)
                after = controller.adb.current_package()
            return {
                "kind": kind,
                "before_package": before,
                "target_package": package,
                "after_package": after,
                "url": url,
            }

        raise ValueError("kind must be package or browser")

    def open_context(args: dict[str, Any]) -> dict[str, Any]:
        kind = args.get("kind")
        if kind == "package":
            destination = args.get("target_package")
        else:
            destination = args.get("expected_package")
        return {
            "service": INTERACTION_SERVICE,
            "destination": destination,
            "permission_scope": INTERACTION_OPEN_SCOPE,
        }

    registry.register(ToolDefinition(
        name="interaction.open",
        description=(
            "Switch to one explicit Android package or CORE Browser and "
            "verify the foreground transition."
        ),
        risk=RiskLevel.REVERSIBLE,
        affected_systems=("Android", "application"),
        permission_context=open_context,
        handler=open_target,
        verifier=lambda args, result: VerificationResult(
            ok=(
                isinstance(result, dict)
                and result.get("after_package")
                == (
                    args.get("target_package")
                    if args.get("kind") == "package"
                    else args.get("expected_package")
                )
            ),
            detail="Requested interaction target is foreground",
        ),
    ))
    def perform(args: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "channel",
            "expected_package",
            "action",
            "precondition",
            "postcondition",
            "recovery",
            "timeout_seconds",
            "ensure_foreground",
            "cycle",
        }
        unknown = set(args) - allowed
        if unknown:
            raise ValueError(
                f"unsupported interaction.perform fields: {sorted(unknown)}"
            )
        required = {
            "channel",
            "expected_package",
            "action",
            "postcondition",
        }
        if not required <= set(args):
            raise ValueError(
                "interaction.perform requires channel, expected_package, "
                "action and postcondition"
            )
        channel = args["channel"]
        if channel not in {"android", "browser"}:
            raise ValueError("channel must be android or browser")
        package = _package(args)
        action = args["action"]
        postcondition = args["postcondition"]
        if not isinstance(action, dict):
            raise ValueError("action must be an object")
        if not isinstance(postcondition, dict):
            raise ValueError("postcondition must be an object")

        if bool(args.get("ensure_foreground", False)):
            current = controller.adb.current_package()
            if current != package:
                if package != "ai.world.core":
                    raise ValueError(
                        "ensure_foreground is restricted to CORE Browser"
                    )
                controller.launch_browser(None)
                deadline = time.monotonic() + 2.0
                current = controller.adb.current_package()
                while current != package and time.monotonic() < deadline:
                    time.sleep(0.05)
                    current = controller.adb.current_package()
                if current != package:
                    raise ValueError(
                        "CORE Browser did not become foreground before action"
                    )

        precondition = args.get("precondition")
        fast_package_path = (
            bool(args.get("ensure_foreground", False))
            and precondition is None
            and postcondition.get("kind") in {
                "package_equals",
                "native_package_equals",
            }
        )
        if fast_package_path:
            before = capture_package_state(controller, channel=channel)
        else:
            before = capture_state(
                controller,
                channel=channel,
                expected_package=package,
            )
        precondition = args.get("precondition")
        if precondition is not None:
            ok, detail = evaluate_condition(
                before,
                precondition,
            )
            if not ok:
                raise ValueError(
                    f"interaction precondition failed: {detail}"
                )

        if channel == "android":
            action_result = perform_android_action(
                controller,
                expected_package=package,
                action=action,
            )
        else:
            action_result = perform_browser_action(
                controller,
                expected_package=package,
                action=action,
            )
            if isinstance(action_result, dict):
                action_result = dict(action_result)
                action_result["package_after"] = controller.adb.current_package()

        if postcondition.get("kind") == "native_action_ok":
            if (
                channel != "android"
                or package != "ai.world.core"
                or action.get("kind") != "swipe"
                or not bool(args.get("ensure_foreground", False))
            ):
                raise ValueError(
                    "native_action_ok is restricted to bounded CORE Browser swipes"
                )
            after = capture_package_state(controller, channel=channel)
            post_ok = bool(
                isinstance(action_result, dict)
                and action_result.get("ok") is True
            )
            post_detail = (
                "authenticated native swipe accepted after exact "
                "expected-package precondition"
                if post_ok
                else "native swipe was not accepted"
            )
        elif postcondition.get("kind") == "native_package_equals":
            wanted_package = postcondition.get("value")
            if not isinstance(wanted_package, str) or not wanted_package:
                raise ValueError("native_package_equals requires value")
            after = capture_package_state(controller, channel=channel)
            native_package = (
                action_result.get("package_after")
                if isinstance(action_result, dict)
                else None
            )
            post_ok = native_package == wanted_package
            post_detail = (
                f"native package_after={native_package!r} "
                f"expected={wanted_package!r}"
            )
        else:
            after, post_ok, post_detail = wait_for_condition(
                controller,
                channel=channel,
                expected_package=package,
                condition=postcondition,
                before=before,
                timeout_seconds=float(args.get("timeout_seconds", 2.5)),
            )

        recovery_attempted = False
        recovery_met = False
        recovery_detail = None
        if not post_ok and args.get("recovery") == "back_once":
            recovery_attempted = True
            controller.back(expected_package=package)
            try:
                recovered = capture_state(
                    controller,
                    channel=channel,
                    expected_package=package,
                )
                recovery_met = (
                    recovered.signature == before.signature
                    and recovered.package == before.package
                )
                recovery_detail = (
                    "returned-to-pre-action-state"
                    if recovery_met
                    else "recovery-state-differs"
                )
            except Exception as exc:
                recovery_detail = (
                    f"recovery-observation-failed: "
                    f"{type(exc).__name__}: {exc}"
                )

        return {
            "channel": channel,
            "expected_package": package,
            "action_kind": action.get("kind"),
            "before_signature": before.signature,
            "after_signature": after.signature,
            "action_result": action_result,
            "postcondition_met": post_ok,
            "postcondition_detail": post_detail,
            "recovery_attempted": recovery_attempted,
            "recovery_met": recovery_met,
            "recovery_detail": recovery_detail,
        }

    def verify_perform(
        args: dict[str, Any],
        result: Any,
    ) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and result.get("channel") == args.get("channel")
            and result.get("expected_package")
            == args.get("expected_package")
            and result.get("postcondition_met") is True
        )
        if ok:
            detail = "Interaction postcondition independently verified"
        elif isinstance(result, dict) and result.get("recovery_attempted"):
            detail = (
                "Interaction postcondition failed; bounded recovery "
                f"attempted: {result.get('recovery_detail')}"
            )
        else:
            detail = "Interaction postcondition verification failed"
        return VerificationResult(ok=ok, detail=detail)

    registry.register(ToolDefinition(
        name="interaction.perform",
        description=(
            "Perform one Android UI or CORE Browser DOM action only after "
            "an exact package precondition and require a verified postcondition."
        ),
        risk=RiskLevel.MODERATE_EXTERNAL,
        affected_systems=("Android", "CORE Browser", "interaction"),
        permission_context=lambda args: {
            "service": INTERACTION_SERVICE,
            "destination": args.get("expected_package"),
            "permission_scope": INTERACTION_ACTION_SCOPE,
        },
        handler=perform,
        verifier=verify_perform,
    ))
