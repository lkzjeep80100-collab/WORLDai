#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import argparse
import fcntl
import json
import os
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
for path in (
    ROOT / "core-android" / "src",
    ROOT / "core-orchestrator" / "src",
    ROOT / "core-router" / "src",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
    ROOT / "core-runtime" / "src",
    ROOT / "core-memory" / "src",
    ROOT / "core-memory" / "adapters",
):
    sys.path.insert(0, str(path))

from approval_transport import ApprovalFileTransport
from bootstrap import build_components
from mission_transport import MissionFileTransport
from native_client import NativeAccessibilityClient
from task_runtime import PersistentTaskRuntime, TaskStore


STATE = ROOT / "core-android" / "state"
TASK_STORE = ROOT / "core-runtime" / "state" / "tasks.json"
RELOAD_REQUEST = STATE / "runtime-v02.reload"


def atomic_json(path: Path, payload: dict) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temp, path)


def native_status() -> dict:
    client = NativeAccessibilityClient(
        token_path=STATE / "native-token"
    )
    try:
        status = client.status()
        return {
            "ready": bool(status.get("ready")),
            "version": status.get("version"),
            "transport": status.get("transport"),
            "persistent": bool(status.get("persistent")),
            "authenticated": bool(client.is_ready()),
        }
    except Exception as exc:
        return {
            "ready": False,
            "authenticated": False,
            "error": f"{type(exc).__name__}: {exc}",
        }


def heartbeat(store: TaskStore, *, started_at: float) -> None:
    tasks = store.list()
    counts: dict[str, int] = {}
    for task in tasks:
        counts[task.state.value] = counts.get(task.state.value, 0) + 1
    atomic_json(
        STATE / "runtime-v02.json",
        {
            "runtime": "CORE Android Runtime v0.2",
            "pid": os.getpid(),
            "started_at": started_at,
            "updated_at": time.time(),
            "native": native_status(),
            "task_counts": counts,
            "queue_depth": counts.get("QUEUED", 0),
            "waiting_permission": counts.get("WAITING_PERMISSION", 0),
        },
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="CORE Android Runtime v0.2 persistent task daemon"
    )
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv[1:])
    if not 0.2 <= args.interval <= 10.0:
        parser.error("--interval must be between 0.2 and 10 seconds")

    STATE.mkdir(parents=True, exist_ok=True)
    lock_file = (STATE / "runtime-v02.lock").open("a+")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("CORE Android Runtime v0.2 is already running")
        return 2

    store = TaskStore(TASK_STORE)
    recovered = store.recover_interrupted()

    def submit_mission(goal: str, mission_id: str) -> str:
        task = store.create(
            goal,
            actor="external:chatgpt",
            source=f"mission:{mission_id}",
        )
        return task.id

    missions = MissionFileTransport(
        STATE,
        submit=submit_mission,
    )

    def approve_task(task_id: str, approval_id: str) -> str:
        components = build_components(ROOT)
        try:
            return PersistentTaskRuntime(
                store,
                components,
            ).approve_once(task_id)
        finally:
            components.close()

    approvals = ApprovalFileTransport(
        STATE,
        approve=approve_task,
    )

    started_at = time.time()
    print("CORE Android Runtime v0.2")
    print(f"Recovered interrupted tasks: {recovered}")
    print(f"Mission inbox: {missions.inbox}")
    print(f"Approval inbox: {approvals.inbox}")
    print("Mission ingress cannot choose tools, risk or authorization.")
    print("Approval ingress can only approve one persisted waiting task.")
    print("No arbitrary shell transport.")

    last_heartbeat = 0.0
    try:
        while True:
            missions.process_pending()
            approvals.process_pending()

            task = store.next_queued()
            if task is not None:
                components = build_components(ROOT)
                try:
                    result = PersistentTaskRuntime(
                        store,
                        components,
                    ).run_task(task.id)
                    print(
                        f"Task {result.id}: {result.state.value} "
                        f"(attempt {result.attempts})"
                    )
                finally:
                    components.close()

            now = time.time()
            if now - last_heartbeat >= 2.0:
                heartbeat(store, started_at=started_at)
                last_heartbeat = now

            if args.once:
                heartbeat(store, started_at=started_at)
                return 0

            if RELOAD_REQUEST.exists():
                RELOAD_REQUEST.unlink()
                heartbeat(store, started_at=started_at)
                print("CORE controlled reload requested.", flush=True)
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                lock_file.close()
                os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve()), *argv[1:]])

            time.sleep(args.interval)
    except KeyboardInterrupt:
        heartbeat(store, started_at=started_at)
        print("CORE Android Runtime v0.2 stopped.")
        return 0
    finally:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        lock_file.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
