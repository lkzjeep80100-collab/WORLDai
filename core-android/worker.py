#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import argparse
import json
import os
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
for path in (
    ROOT / "core-android" / "src",
    ROOT / "core-bridge" / "src",
    ROOT / "core-orchestrator" / "src",
    ROOT / "core-router" / "src",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
    ROOT / "core-runtime" / "src",
    ROOT / "core-memory" / "src",
    ROOT / "core-memory" / "adapters",
):
    sys.path.insert(0, str(path))

from bootstrap import build_components
from file_transport import (
    ALLOWED_ANDROID_TOOLS,
    AndroidFileTransport,
)
from service import BridgeService


def execute_once(tool: str, arguments: dict):
    components = build_components(ROOT)
    try:
        service = BridgeService(
            components,
            actor="external:chatgpt",
        )
        return service.execute_tool(tool, arguments)
    finally:
        components.close()

def write_worker_status(state_dir: Path, status: str) -> None:
    path = state_dir / "worker-status.json"
    payload = {
        "status": status,
        "pid": os.getpid(),
        "actor": "external:chatgpt",
        "allowed_tools": sorted(ALLOWED_ANDROID_TOOLS),
        "updated_at": time.time(),
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="CORE Android file-transport worker"
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.35,
        help="poll interval in seconds",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="process current inbox then exit",
    )
    args = parser.parse_args(argv[1:])

    if not 0.1 <= args.interval <= 5.0:
        parser.error("--interval must be between 0.1 and 5.0")

    transport = AndroidFileTransport(
        ROOT / "core-android" / "state",
        execute=execute_once,
    )

    print("CORE Android worker v0.1")
    print("Actor: external:chatgpt")
    print(f"Inbox: {transport.inbox}")
    print("Allowed transport tools:")
    for name in sorted(ALLOWED_ANDROID_TOOLS):
        print(f"  - {name}")
    print("No arbitrary shell transport.")

    state_dir = ROOT / "core-android" / "state"
    write_worker_status(state_dir, "RUNNING")
    last_heartbeat = time.time()

    try:
        while True:
            processed = transport.process_pending()
            if processed:
                print(f"Processed {processed} request(s)")
            now = time.time()
            if now - last_heartbeat >= 2.0:
                write_worker_status(state_dir, "RUNNING")
                last_heartbeat = now
            if args.once:
                write_worker_status(state_dir, "STOPPED")
                return 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        write_worker_status(state_dir, "STOPPED")
        print("CORE Android worker stopped.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
