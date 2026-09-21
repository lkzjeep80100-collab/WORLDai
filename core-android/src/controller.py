from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import hashlib
import json
import time

from adb_client import ADBClient, ADBError
from ui_model import UIHierarchy, UINode


class UIPolicyError(PermissionError):
    pass


@dataclass(frozen=True)
class Observation:
    serial: str
    package: str | None
    screenshot_path: str
    screenshot_sha256: str
    hierarchy_path: str
    node_count: int
    visible_count: int
    clickable_count: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "serial": self.serial,
            "package": self.package,
            "screenshot_path": self.screenshot_path,
            "screenshot_sha256": self.screenshot_sha256,
            "hierarchy_path": self.hierarchy_path,
            "node_count": self.node_count,
            "visible_count": self.visible_count,
            "clickable_count": self.clickable_count,
        }

class AndroidUIController:
    """
    Narrow Android UI controller for the ADB prototype.

    Action methods require the caller to name the foreground package they
    expect. This prevents a stale plan from silently acting on another app
    after focus changes.
    """

    def __init__(
        self,
        adb: ADBClient,
        *,
        state_dir: str | Path,
    ) -> None:
        self.adb = adb
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)

    def assert_foreground(self, expected_package: str) -> str:
        if not expected_package:
            raise UIPolicyError("expected_package is required")
        current = self.adb.current_package()
        if current != expected_package:
            raise UIPolicyError(
                "Foreground package changed: "
                f"expected={expected_package!r}, current={current!r}"
            )
        return current

    def observe(self, *, label: str = "current") -> Observation:
        serial = self.adb.require_device()
        package = self.adb.current_package()
        png = self.adb.capture_png()
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ADBError("screen capture is not a PNG")

        xml = self.adb.dump_ui_xml()
        hierarchy = UIHierarchy.from_xml(xml)

        safe_label = "".join(
            ch if ch.isalnum() or ch in "-_" else "_"
            for ch in label
        )[:64] or "current"
        timestamp = int(time.time() * 1000)
        stem = f"{timestamp}-{safe_label}"
        png_path = self.state_dir / f"{stem}.png"
        xml_path = self.state_dir / f"{stem}.xml"
        png_path.write_bytes(png)
        xml_path.write_text(xml, encoding="utf-8")

        observation = Observation(
            serial=serial,
            package=package,
            screenshot_path=str(png_path),
            screenshot_sha256=hashlib.sha256(png).hexdigest(),
            hierarchy_path=str(xml_path),
            node_count=len(hierarchy.nodes),
            visible_count=len(hierarchy.visible_nodes()),
            clickable_count=len(hierarchy.clickable_nodes()),
        )
        latest = self.state_dir / "latest-observation.json"
        latest.write_text(
            json.dumps(
                observation.as_dict(),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return observation

    def inspect(self) -> UIHierarchy:
        return UIHierarchy.from_xml(self.adb.dump_ui_xml())

    def tap(
        self,
        x: int,
        y: int,
        *,
        expected_package: str,
    ) -> None:
        self.assert_foreground(expected_package)
        self.adb.tap(
            x,
            y,
            expected_package=expected_package,
        )

    def tap_node(
        self,
        node: UINode,
        *,
        expected_package: str,
    ) -> tuple[int, int]:
        if not node.enabled:
            raise UIPolicyError("UI node is disabled")
        self.assert_foreground(expected_package)
        x, y = node.bounds.center
        self.adb.tap(
            x,
            y,
            expected_package=expected_package,
        )
        return x, y

    def tap_text(
        self,
        text: str,
        *,
        expected_package: str,
        exact: bool = True,
    ) -> tuple[int, int]:
        hierarchy = self.inspect()
        matches = hierarchy.find(text=text, exact=exact)
        enabled = [
            node
            for node in matches
            if node.enabled and node.bounds.right > node.bounds.left
        ]
        clickable_enabled = [
            node
            for node in enabled
            if node.clickable
        ]
        if len(clickable_enabled) == 1:
            target = clickable_enabled[0]
        elif len(enabled) == 1:
            target = enabled[0]
        else:
            raise UIPolicyError(
                "Expected one clickable matching node or one unique matching node, "
                f"got clickable={len(clickable_enabled)}, enabled={len(enabled)}"
            )
        return self.tap_node(
            target,
            expected_package=expected_package,
        )

    def swipe(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        *,
        expected_package: str,
        duration_ms: int = 300,
    ) -> Any:
        self.assert_foreground(expected_package)
        return self.adb.swipe(
            x1,
            y1,
            x2,
            y2,
            duration_ms,
            expected_package=expected_package,
        )

    def text(
        self,
        value: str,
        *,
        expected_package: str,
    ) -> None:
        self.assert_foreground(expected_package)
        self.adb.text(
            value,
            expected_package=expected_package,
        )

    def back(self, *, expected_package: str) -> None:
        self.assert_foreground(expected_package)
        self.adb.back(
            expected_package=expected_package,
        )

    def home(self) -> None:
        self.adb.home()

    def open_settings(self) -> None:
        self.adb.open_settings()

    def launch_package(self, package: str) -> None:
        self.adb.launch_package(package)

    def launch_browser(self, url: str | None = None) -> None:
        method = getattr(self.adb, "launch_browser", None)
        if method is None:
            raise UIPolicyError(
                "Current Android backend does not expose CORE Browser launch"
            )
        method(url)

    def browser_dom_snapshot(
        self,
        *,
        expected_package: str,
    ) -> list[dict[str, Any]]:
        self.assert_foreground(expected_package)
        method = getattr(self.adb, "dom_snapshot", None)
        if method is None:
            raise UIPolicyError(
                "Current Android backend does not expose CORE Browser DOM"
            )
        result = method()
        if not isinstance(result, list):
            raise UIPolicyError("CORE Browser DOM snapshot is invalid")
        return [item for item in result if isinstance(item, dict)]

    def browser_dom_click(
        self,
        *,
        expected_package: str,
        by: str,
        selector: str,
    ) -> dict[str, Any]:
        self.assert_foreground(expected_package)
        method = getattr(self.adb, "dom_click", None)
        if method is None:
            raise UIPolicyError(
                "Current Android backend does not expose CORE Browser DOM click"
            )
        result = method(by, selector)
        if not isinstance(result, dict):
            raise UIPolicyError("CORE Browser DOM click result is invalid")
        return result

    def browser_dom_fill(
        self,
        *,
        expected_package: str,
        by: str,
        selector: str,
        value: str,
    ) -> dict[str, Any]:
        self.assert_foreground(expected_package)
        method = getattr(self.adb, "dom_fill", None)
        if method is None:
            raise UIPolicyError(
                "Current Android backend does not expose CORE Browser DOM fill"
            )
        result = method(by, selector, value)
        if not isinstance(result, dict):
            raise UIPolicyError("CORE Browser DOM fill result is invalid")
        return result
