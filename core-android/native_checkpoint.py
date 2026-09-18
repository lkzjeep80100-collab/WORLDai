#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import json
import struct
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "core-android" / "src"
sys.path.insert(0, str(SRC))

from adb_client import ADBError
from controller import AndroidUIController
from native_client import NativeAccessibilityClient, NativeBridgeError


def png_size(path: str | Path) -> tuple[int, int]:
    raw = Path(path).read_bytes()
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG")
    return struct.unpack(">II", raw[16:24])


def main() -> int:
    native = NativeAccessibilityClient(
        token_path=ROOT / "core-android" / "state" / "native-token"
    )
    controller = AndroidUIController(
        native,
        state_dir=ROOT / "core-android" / "state",
    )
    result = {
        "checkpoint": "CORE Android Native Accessibility Bridge v0.1",
        "status": "FAILED",
        "transport": "127.0.0.1:8765",
    }

    try:
        result["device"] = native.require_device()
        initial = controller.observe(label="native-initial")
        result["initial_package"] = initial.package
        result["initial_nodes"] = initial.node_count

        controller.open_settings()
        time.sleep(0.8)
        before = controller.observe(label="native-settings-before")
        result["settings_package"] = before.package
        result["settings_nodes"] = before.node_count
        if before.package != "com.android.settings":
            raise RuntimeError("Android Settings did not become foreground")

        width, height = png_size(before.screenshot_path)
        controller.swipe(
            width // 2,
            int(height * 0.72),
            width // 2,
            int(height * 0.32),
            expected_package="com.android.settings",
            duration_ms=350,
        )
        time.sleep(0.7)
        after = controller.observe(label="native-settings-after")
        result["settings_after_nodes"] = after.node_count
        result["swipe_screen_changed"] = (
            after.screenshot_sha256 != before.screenshot_sha256
        )
        if after.package != "com.android.settings":
            raise RuntimeError("gesture escaped the authorized package")
        if not result["swipe_screen_changed"]:
            raise RuntimeError("gesture completed but screen did not change")

        controller.home()
        time.sleep(0.5)
        home = controller.observe(label="native-home")
        result["home_package"] = home.package
        result["observation_ok"] = True
        result["package_guard_ok"] = True
        result["action_ok"] = True
        result["status"] = "PASS"
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    except (
        ADBError,
        NativeBridgeError,
        PermissionError,
        RuntimeError,
        ValueError,
    ) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
