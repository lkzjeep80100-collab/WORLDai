from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-orchestrator" / "src",
    ROOT / "core-router" / "src",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
    ROOT / "core-runtime" / "src",
    ROOT / "core-memory" / "src",
    ROOT / "core-android" / "src",
    ROOT / "core-memory" / "adapters",
):
    sys.path.insert(0, str(path))

from bootstrap import build_components
from lifecycle import CoreState
from multi_step import WorkflowStatus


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
        "- Android Bridge is not implemented yet.\n"
        "- Router remains deterministic.\n\n"
        "## Next engineering step\n\n"
        "Continue hardening.\n",
        encoding="utf-8",
    )
    (canonical / "05_CORE_ARCHITECTURE.md").write_text(
        "# CORE Architecture\n\n"
        "Identity, Memory, Runtime, Permissions, Tools, Router, Android.\n",
        encoding="utf-8",
    )

    components = build_components(root)
    try:
        before = components.memory_storage.count()
        result = components.workflow.handle_goal(
            "Analyse WORLDai et dis-moi ce qu'il manque"
        )

        assert result.status == WorkflowStatus.COMPLETED
        assert len(result.steps) == 3
        assert all(
            item.tool_result.status.value == "COMPLETED"
            for item in result.steps
        )
        assert result.summary is not None
        assert result.summary["all_expected_present"] is True
        assert result.summary["missing_organs"] == []
        assert len(result.summary["known_limitations"]) == 2
        assert result.summary["canonical_architecture_loaded"] is True
        assert result.memory_record_id is not None
        assert components.memory_storage.count() == before + 4
        assert components.runtime.lifecycle.state == CoreState.LISTEN

        remembered = components.memory_storage.get(
            result.memory_record_id
        )
        assert remembered is not None
        assert remembered.value["workflow_id"] == result.plan.id
        assert remembered.value["summary"]["known_limitations"]
        print(
            "GOAL -> PLAN -> 3 TOOLS -> VERIFY -> "
            "SYNTHESIZE -> REMEMBER: OK"
        )
        print("MULTI-STEP RESULTS PERSISTED: OK")
        print("MULTI-STEP LOOP RETURNS TO LISTEN: OK")
    finally:
        components.close()

print("CORE MULTI-STEP LOOP: PASS")
