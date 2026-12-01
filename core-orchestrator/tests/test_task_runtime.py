from dataclasses import replace
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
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
from task_runtime import (
    PersistentTaskRuntime,
    TaskState,
    TaskStore,
)


with tempfile.TemporaryDirectory() as tmpdir:
    root = Path(tmpdir)
    for name in (
        "core-identity",
        "core-memory",
        "core-runtime",
        "core-permissions",
        "core-tools",
        "core-router",
        "core-orchestrator",
        "core-bridge",
        "core-android",
        "docs",
    ):
        (root / name).mkdir(parents=True, exist_ok=True)

    canonical = root / "docs" / "canonical-spec"
    canonical.mkdir(parents=True, exist_ok=True)
    (root / "docs" / "CORE_STATE.md").write_text(
        "# CORE State\n\n"
        "## Known limitations\n\n"
        "- Runtime task persistence test limitation.\n",
        encoding="utf-8",
    )
    (canonical / "05_CORE_ARCHITECTURE.md").write_text(
        "# CORE Architecture\n\n"
        "Identity, Memory, Runtime, Permissions, Tools, Router, Android.\n",
        encoding="utf-8",
    )

    store = TaskStore(root / "core-runtime" / "state" / "tasks.json")

    queued = store.create(
        "Analyse WORLDai et dis-moi ce qu'il manque",
        actor="CORE",
        source="test",
    )
    assert queued.state == TaskState.QUEUED
    print("PERSISTENT TASK SUBMIT: OK")

    components = build_components(root)
    try:
        result = PersistentTaskRuntime(store, components).run_task(queued.id)
        assert result.state == TaskState.COMPLETED
        assert result.attempts == 1
        assert result.result["kind"] == "workflow"
        assert result.result["summary"]["all_expected_present"] is True
        assert result.result["memory_record_id"]
        assert store.get(queued.id).state == TaskState.COMPLETED
        print("PERSISTENT TASK EXECUTE + MEMORY: OK")
    finally:
        components.close()

    interrupted = store.create(
        "Donne-moi l'état du projet WORLDai",
        actor="CORE",
        source="test",
    )
    store.replace(
        replace(
            interrupted,
            state=TaskState.RUNNING,
            attempts=1,
        )
    )
    assert store.recover_interrupted() == 1
    recovered = store.get(interrupted.id)
    assert recovered.state == TaskState.QUEUED
    assert "interrupted" in recovered.error
    print("INTERRUPTED TASK RECOVERY: OK")

    components = build_components(root)
    try:
        resumed = PersistentTaskRuntime(store, components).run_task(
            interrupted.id
        )
        assert resumed.state == TaskState.COMPLETED
        assert resumed.attempts == 2
        print("RECOVERED TASK RESUMES SAFELY: OK")
    finally:
        components.close()

    terminal_tests = root / "core-tools" / "tests"
    terminal_tests.mkdir(parents=True, exist_ok=True)
    terminal_test = terminal_tests / "test_terminal_tools.py"
    terminal_test.write_text(
        "print('TEMP TERMINAL TEST PASS')\n",
        encoding="utf-8",
    )

    guarded = store.create(
        "test terminal",
        actor="CORE",
        source="test",
    )
    components = build_components(root)
    try:
        runner = PersistentTaskRuntime(store, components)
        waiting = runner.run_task(guarded.id)
        assert waiting.state == TaskState.WAITING_PERMISSION
        assert waiting.permission_required["tool"] == "terminal.python_test"
        assert waiting.permission_required["risk"] == 3
        authorization_id = runner.approve_once(guarded.id, minutes=5)
        assert isinstance(authorization_id, str) and authorization_id
        assert store.get(guarded.id).state == TaskState.QUEUED
        completed = runner.run_task(guarded.id)
        assert completed.state == TaskState.COMPLETED
        assert completed.attempts == 2
        assert "TEMP TERMINAL TEST PASS" in completed.result["output"]["stdout"]
        print("SIGNED ONE-TIME SENSITIVE APPROVAL RESUMES TASK: OK")

        authorization_store = components.permissions.authorization_store
        stored = authorization_store.get(authorization_id)
        assert stored is not None and stored.use_count == 1
        assert authorization_store.consume(authorization_id) is False
        print("ONE-TIME APPROVAL CANNOT BE CONSUMED TWICE: OK")

        terminal_test.write_text(
            "print('CHANGED TERMINAL TEST PASS')\n",
            encoding="utf-8",
        )
        changed = store.create(
            "test terminal",
            actor="CORE",
            source="test",
        )
        changed_waiting = runner.run_task(changed.id)
        assert changed_waiting.state == TaskState.WAITING_PERMISSION
        assert changed_waiting.permission_required["tool"] == "terminal.python_test"
        print("CODE HASH CHANGE REQUIRES NEW APPROVAL: OK")
    finally:
        components.close()

    unsupported = store.create(
        "Raconte-moi une histoire",
        actor="CORE",
        source="test",
    )
    components = build_components(root)
    try:
        result = PersistentTaskRuntime(store, components).run_task(
            unsupported.id
        )
        assert result.state == TaskState.UNSUPPORTED
        assert result.result["kind"] == "single-step"
        print("UNSUPPORTED TASK DOES NOT INVENT ACTIONS: OK")
    finally:
        components.close()

print("CORE PERSISTENT TASK RUNTIME: PASS")
