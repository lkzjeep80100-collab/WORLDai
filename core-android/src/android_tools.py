from __future__ import annotations

from pathlib import Path
from typing import Any
import time

from founder_mode import allowed_android_packages
from permissions import RiskLevel
from registry import ToolDefinition, ToolRegistry
from verification import VerificationResult

from controller import AndroidUIController


ANDROID_UI_SERVICE = "android-ui"
ANDROID_UI_SCOPE = "interactive"
ANDROID_OBSERVE_SCOPE = "observe"


def _required_package(args: dict[str, Any]) -> str:
    package = args.get("expected_package")
    if not isinstance(package, str) or not package:
        raise ValueError("expected_package is required")
    return package


def register_android_tools(
    registry: ToolRegistry,
    controller: AndroidUIController,
    project_root: str | Path,
) -> None:
    def _assert_package_allowed(package: str) -> None:
        allowed = allowed_android_packages(project_root)
        if package not in allowed:
            raise ValueError(
                "Android package is not in the founder allowlist: "
                f"{package}"
            )
    def foreground(args: dict[str, Any]) -> dict[str, Any]:
        if args:
            raise ValueError("android.foreground.package accepts no arguments")
        return {"package": controller.adb.current_package()}

    def observe(args: dict[str, Any]) -> dict[str, Any]:
        allowed = {"label", "expected_package"}
        unknown = set(args) - allowed
        if unknown:
            raise ValueError(
                f"unsupported android.screen.observe arguments: "
                f"{sorted(unknown)}"
            )
        package = _required_package(args)
        controller.assert_foreground(package)
        label = args.get("label", "core")
        if not isinstance(label, str):
            raise ValueError("label must be a string")
        return controller.observe(label=label).as_dict()

    def verify_observe(
        args: dict[str, Any],
        result: Any,
    ) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and isinstance(result.get("serial"), str)
            and result.get("package") == args.get("expected_package")
            and len(result.get("screenshot_sha256", "")) == 64
            and isinstance(result.get("node_count"), int)
        )
        return VerificationResult(
            ok=ok,
            detail=(
                "Android screenshot and UI hierarchy captured"
                if ok
                else "Android observation verification failed"
            ),
        )

    def inspect(args: dict[str, Any]) -> dict[str, Any]:
        if set(args) != {"expected_package"}:
            raise ValueError(
                "android.ui.inspect requires exactly expected_package"
            )
        package = _required_package(args)
        controller.assert_foreground(package)
        hierarchy = controller.inspect()
        return {
            "package": controller.adb.current_package(),
            "node_count": len(hierarchy.nodes),
            "visible": [
                node.as_dict()
                for node in hierarchy.visible_nodes()
            ],
        }

    def verify_inspect(
        args: dict[str, Any],
        result: Any,
    ) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and result.get("package") == args.get("expected_package")
            and isinstance(result.get("node_count"), int)
            and isinstance(result.get("visible"), list)
        )
        return VerificationResult(
            ok=ok,
            detail=(
                "Android UI hierarchy is structured"
                if ok
                else "Android UI hierarchy verification failed"
            ),
        )

    def open_app(args: dict[str, Any]) -> dict[str, Any]:
        if set(args) != {"package"}:
            raise ValueError("android.app.open requires exactly package")
        package = args["package"]
        if not isinstance(package, str) or not package:
            raise ValueError("package must be a non-empty string")
        _assert_package_allowed(package)
        controller.launch_package(package)

        # Android/HyperOS may accept the launch immediately while the
        # foreground transition finishes asynchronously. Verify the actual
        # package instead of treating a fixed 500 ms delay as authoritative.
        foreground = controller.adb.current_package()
        deadline = time.monotonic() + 4.0
        while foreground != package and time.monotonic() < deadline:
            time.sleep(0.1)
            foreground = controller.adb.current_package()

        return {
            "requested_package": package,
            "foreground_package": foreground,
        }

    def verify_open_app(
        args: dict[str, Any],
        result: Any,
    ) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and result.get("requested_package") == args.get("package")
            and result.get("foreground_package") == args.get("package")
        )
        return VerificationResult(
            ok=ok,
            detail=(
                "Requested Android package is foreground"
                if ok
                else "Android app foreground verification failed"
            ),
        )

    def _ui_signature() -> tuple[tuple[Any, ...], ...]:
        hierarchy = controller.inspect()
        return tuple(
            (
                node.text,
                node.content_desc,
                node.resource_id,
                node.class_name,
                node.bounds.left,
                node.bounds.top,
                node.bounds.right,
                node.bounds.bottom,
            )
            for node in hierarchy.visible_nodes()
        )

    def ui_action(args: dict[str, Any]) -> dict[str, Any]:
        package = _required_package(args)
        kind = args.get("kind")
        before = controller.assert_foreground(package)
        before_signature = _ui_signature()

        if kind == "tap":
            allowed = {"kind", "expected_package", "x", "y"}
            if set(args) != allowed:
                raise ValueError(
                    "tap requires kind, expected_package, x, y"
                )
            controller.tap(
                args["x"],
                args["y"],
                expected_package=package,
            )
        elif kind == "tap_text":
            allowed = {
                "kind",
                "expected_package",
                "text",
                "exact",
            }
            if set(args) - allowed:
                raise ValueError(
                    "tap_text accepts kind, expected_package, text, exact"
                )
            if "text" not in args:
                raise ValueError("tap_text requires text")
            controller.tap_text(
                args["text"],
                expected_package=package,
                exact=bool(args.get("exact", True)),
            )
        elif kind == "swipe":
            allowed = {
                "kind",
                "expected_package",
                "x1",
                "y1",
                "x2",
                "y2",
                "duration_ms",
            }
            if set(args) - allowed:
                raise ValueError("unsupported swipe arguments")
            for required in ("x1", "y1", "x2", "y2"):
                if required not in args:
                    raise ValueError(
                        f"swipe requires {required}"
                    )
            controller.swipe(
                args["x1"],
                args["y1"],
                args["x2"],
                args["y2"],
                expected_package=package,
                duration_ms=args.get("duration_ms", 300),
            )
        elif kind == "text":
            allowed = {
                "kind",
                "expected_package",
                "value",
            }
            if set(args) != allowed:
                raise ValueError(
                    "text requires kind, expected_package, value"
                )
            controller.text(
                args["value"],
                expected_package=package,
            )
        else:
            raise ValueError(
                "kind must be tap, tap_text, swipe, or text"
            )

        deadline = time.monotonic() + 2.0
        after = controller.adb.current_package()
        after_signature = before_signature
        while time.monotonic() < deadline:
            if after != package:
                break
            try:
                after_signature = _ui_signature()
            except Exception:
                after_signature = before_signature
            if after_signature != before_signature:
                break
            time.sleep(0.1)
            after = controller.adb.current_package()

        return {
            "kind": kind,
            "expected_package": package,
            "before_package": before,
            "after_package": after,
            "ui_changed": after_signature != before_signature,
            "before_visible_nodes": len(before_signature),
            "after_visible_nodes": len(after_signature),
        }

    def verify_ui_action(
        args: dict[str, Any],
        result: Any,
    ) -> VerificationResult:
        expected = args.get("expected_package")
        ok = (
            isinstance(result, dict)
            and result.get("kind") == args.get("kind")
            and result.get("before_package") == expected
            and result.get("after_package") == expected
        )
        return VerificationResult(
            ok=ok,
            detail=(
                "Android UI action stayed inside authorized package"
                if ok
                else "Android UI action left or missed authorized package"
            ),
        )

    registry.register(
        ToolDefinition(
            name="android.foreground.package",
            description=(
                "Read only the current Android foreground package name."
            ),
            risk=RiskLevel.OBSERVATION,
            affected_systems=("Android",),
            handler=foreground,
            verifier=lambda args, result: VerificationResult(
                ok=isinstance(result, dict)
                and (
                    result.get("package") is None
                    or isinstance(result.get("package"), str)
                ),
                detail="Foreground package observed",
            ),
        )
    )
    registry.register(
        ToolDefinition(
            name="android.screen.observe",
            description=(
                "Capture the authorized Android package screen and UI hierarchy."
            ),
            risk=RiskLevel.MODERATE_EXTERNAL,
            affected_systems=("Android", "screen"),
            handler=observe,
            verifier=verify_observe,
            permission_context=lambda args: {
                "service": ANDROID_UI_SERVICE,
                "destination": args.get("expected_package"),
                "permission_scope": ANDROID_OBSERVE_SCOPE,
            },
        )
    )
    registry.register(
        ToolDefinition(
            name="android.ui.inspect",
            description=(
                "Inspect the authorized Android package UI hierarchy."
            ),
            risk=RiskLevel.MODERATE_EXTERNAL,
            affected_systems=("Android", "screen"),
            handler=inspect,
            verifier=verify_inspect,
            permission_context=lambda args: {
                "service": ANDROID_UI_SERVICE,
                "destination": args.get("expected_package"),
                "permission_scope": ANDROID_OBSERVE_SCOPE,
            },
        )
    )
    registry.register(
        ToolDefinition(
            name="android.app.open",
            description=(
                "Open one explicit Android package and verify foreground."
            ),
            risk=RiskLevel.REVERSIBLE,
            affected_systems=("Android", "application"),
            handler=open_app,
            verifier=verify_open_app,
            permission_context=lambda args: {
                "destination": args.get("package")
            },
        )
    )
    registry.register(
        ToolDefinition(
            name="android.ui.action",
            description=(
                "Perform one scoped Android UI action inside the expected "
                "foreground package."
            ),
            risk=RiskLevel.MODERATE_EXTERNAL,
            affected_systems=("Android", "screen", "application"),
            handler=ui_action,
            verifier=verify_ui_action,
            permission_context=lambda args: {
                "service": ANDROID_UI_SERVICE,
                "destination": args.get("expected_package"),
                "permission_scope": ANDROID_UI_SCOPE,
            },
        )
    )
