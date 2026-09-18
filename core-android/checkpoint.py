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

from adb_client import ADBClient, ADBError
from controller import AndroidUIController


def png_size(path: str | Path) -> tuple[int, int]:
    raw = Path(path).read_bytes()
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG")
    return struct.unpack(">II", raw[16:24])


def main() -> int:
    adb = ADBClient()
    controller = AndroidUIController(
        adb,
        state_dir=ROOT / "core-android" / "state",
    )

    result = {
        "checkpoint": "CORE Android UI Bridge v0.1",
        "status": "FAILED",
    }

    try:
        serial = adb.require_device()
        result["device"] = serial

        initial = controller.observe(label="checkpoint-initial")
        result["initial_package"] = initial.package
        result["initial_nodes"] = initial.node_count

        controller.open_settings()
        time.sleep(1.0)

        settings_before = controller.observe(
            label="checkpoint-settings-before"
        )
        result["settings_package"] = settings_before.package
        result["settings_nodes"] = settings_before.node_count

        if settings_before.package != "com.android.settings":
            raise RuntimeError(
                "Android Settings did not become foreground. "
                "Unlock the phone and retry."
            )

        width, height = png_size(
            settings_before.screenshot_path
        )
        x = width // 2
        y1 = int(height * 0.72)
        y2 = int(height * 0.32)

        # The human may still be looking at Termux while this script runs.
        # If focus was stolen after the first observation, re-open Settings
        # and retry the harmless swipe a few times rather than failing the
        # checkpoint with a raw policy exception.
        swipe_done = False
        for attempt in range(3):
            current = adb.current_package()
            if current != "com.android.settings":
                controller.open_settings()
                time.sleep(0.6)
            try:
                controller.swipe(
                    x,
                    y1,
                    x,
                    y2,
                    expected_package="com.android.settings",
                    duration_ms=350,
                )
                swipe_done = True
                break
            except PermissionError:
                time.sleep(0.4)

        if not swipe_done:
            raise RuntimeError(
                "Could not keep Android Settings in foreground long enough "
                "to perform the package-guarded swipe"
            )

        time.sleep(0.8)

        settings_after = controller.observe(
            label="checkpoint-settings-after"
        )
        if settings_after.package != "com.android.settings":
            raise RuntimeError(
                "Swipe left the authorized Settings package"
            )

        result["swipe_screen_changed"] = (
            settings_after.screenshot_sha256
            != settings_before.screenshot_sha256
        )
        result["settings_after_nodes"] = settings_after.node_count

        controller.home()
        time.sleep(0.6)
        home = controller.observe(label="checkpoint-home")
        result["home_package"] = home.package

        result["observation_ok"] = (
            initial.node_count >= 0
            and settings_before.node_count >= 0
            and len(initial.screenshot_sha256) == 64
            and len(settings_before.screenshot_sha256) == 64
        )
        result["package_guard_ok"] = True
        result["action_ok"] = bool(
            result["swipe_screen_changed"]
        )

        if not result["action_ok"]:
            raise RuntimeError(
                "Swipe executed but screen hash did not change"
            )

        result["status"] = "PASS"
        print(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    except (ADBError, RuntimeError, ValueError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        print(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
