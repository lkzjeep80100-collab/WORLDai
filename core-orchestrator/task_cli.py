#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import argparse
import json
import sys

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

from bootstrap import build_components
from task_runtime import PersistentTaskRuntime, TaskStore


STORE = ROOT / "core-runtime" / "state" / "tasks.json"


def task_json(task):
    return json.dumps(task.as_dict(), ensure_ascii=False, indent=2)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="CORE Runtime v0.2 task control")
    sub = parser.add_subparsers(dest="command", required=True)

    submit = sub.add_parser("submit")
    submit.add_argument("goal")
    submit.add_argument(
        "--actor",
        default="external:chatgpt",
        choices=("CORE", "external:chatgpt"),
    )

    status = sub.add_parser("status")
    status.add_argument("task_id")

    sub.add_parser("list")

    run = sub.add_parser("run")
    run.add_argument("task_id", nargs="?")

    resume = sub.add_parser("resume")
    resume.add_argument("task_id")

    sub.add_parser("recover")

    args = parser.parse_args(argv[1:])
    store = TaskStore(STORE)

    if args.command == "submit":
        task = store.create(args.goal, actor=args.actor, source="task-cli")
        print(task_json(task))
        return 0

    if args.command == "status":
        print(task_json(store.get(args.task_id)))
        return 0

    if args.command == "list":
        print(json.dumps(
            [task.as_dict() for task in store.list()],
            ensure_ascii=False,
            indent=2,
        ))
        return 0

    if args.command == "resume":
        print(task_json(store.resume(args.task_id)))
        return 0

    if args.command == "recover":
        print(json.dumps({"recovered": store.recover_interrupted()}, indent=2))
        return 0

    components = build_components(ROOT)
    try:
        runtime = PersistentTaskRuntime(store, components)
        task = (
            runtime.run_task(args.task_id)
            if args.task_id
            else runtime.run_next()
        )
        if task is None:
            print(json.dumps({"status": "IDLE"}, indent=2))
            return 0
        print(task_json(task))
        return 0 if task.state.value not in {"FAILED"} else 1
    finally:
        components.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
