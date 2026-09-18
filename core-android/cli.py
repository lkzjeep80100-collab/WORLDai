#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import argparse
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "core-android" / "src"
sys.path.insert(0, str(SRC))

from adb_client import ADBClient
from controller import AndroidUIController


def build_controller(args) -> AndroidUIController:
    adb = ADBClient(
        serial=args.serial or os.environ.get("ANDROID_SERIAL")
    )
    return AndroidUIController(
        adb,
        state_dir=ROOT / "core-android" / "state",
    )


def print_json(value) -> None:
    print(
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            default=repr,
        )
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="CORE Android UI Bridge v0.1"
    )
    parser.add_argument("--serial")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status")
    observe = sub.add_parser("observe")
    observe.add_argument("--label", default="current")
    sub.add_parser("inspect")
    sub.add_parser("open-settings")
    sub.add_parser("home")

    back = sub.add_parser("back")
    back.add_argument("--package", required=True)

    launch = sub.add_parser("launch")
    launch.add_argument("package")

    tap = sub.add_parser("tap")
    tap.add_argument("x", type=int)
    tap.add_argument("y", type=int)
    tap.add_argument("--package", required=True)

    tap_text = sub.add_parser("tap-text")
    tap_text.add_argument("text")
    tap_text.add_argument("--package", required=True)
    tap_text.add_argument(
        "--contains",
        action="store_true",
        help="substring match instead of exact text",
    )

    swipe = sub.add_parser("swipe")
    swipe.add_argument("x1", type=int)
    swipe.add_argument("y1", type=int)
    swipe.add_argument("x2", type=int)
    swipe.add_argument("y2", type=int)
    swipe.add_argument("--duration", type=int, default=300)
    swipe.add_argument("--package", required=True)

    text_cmd = sub.add_parser("text")
    text_cmd.add_argument("value")
    text_cmd.add_argument("--package", required=True)

    args = parser.parse_args(argv[1:])
    controller = build_controller(args)

    if args.cmd == "status":
        print_json(
            {
                "device": controller.adb.require_device(),
                "package": controller.adb.current_package(),
            }
        )
        return 0

    if args.cmd == "observe":
        print_json(
            controller.observe(
                label=args.label
            ).as_dict()
        )
        return 0

    if args.cmd == "inspect":
        hierarchy = controller.inspect()
        print_json(
            {
                "package": controller.adb.current_package(),
                "node_count": len(hierarchy.nodes),
                "visible": [
                    node.as_dict()
                    for node in hierarchy.visible_nodes()
                ],
            }
        )
        return 0

    if args.cmd == "open-settings":
        controller.open_settings()
        print_json({"status": "OK", "action": "open-settings"})
        return 0

    if args.cmd == "home":
        controller.home()
        print_json({"status": "OK", "action": "home"})
        return 0

    if args.cmd == "back":
        controller.back(expected_package=args.package)
        print_json(
            {
                "status": "OK",
                "action": "back",
                "expected_package": args.package,
            }
        )
        return 0

    if args.cmd == "launch":
        controller.launch_package(args.package)
        print_json(
            {
                "status": "OK",
                "action": "launch",
                "package": args.package,
            }
        )
        return 0

    if args.cmd == "tap":
        controller.tap(
            args.x,
            args.y,
            expected_package=args.package,
        )
        print_json(
            {
                "status": "OK",
                "action": "tap",
                "x": args.x,
                "y": args.y,
                "expected_package": args.package,
            }
        )
        return 0

    if args.cmd == "tap-text":
        x, y = controller.tap_text(
            args.text,
            expected_package=args.package,
            exact=not args.contains,
        )
        print_json(
            {
                "status": "OK",
                "action": "tap-text",
                "text": args.text,
                "x": x,
                "y": y,
            }
        )
        return 0

    if args.cmd == "swipe":
        controller.swipe(
            args.x1,
            args.y1,
            args.x2,
            args.y2,
            expected_package=args.package,
            duration_ms=args.duration,
        )
        print_json(
            {
                "status": "OK",
                "action": "swipe",
                "expected_package": args.package,
            }
        )
        return 0

    if args.cmd == "text":
        controller.text(
            args.value,
            expected_package=args.package,
        )
        print_json(
            {
                "status": "OK",
                "action": "text",
                "expected_package": args.package,
            }
        )
        return 0

    raise RuntimeError(f"Unhandled command: {args.cmd}")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
