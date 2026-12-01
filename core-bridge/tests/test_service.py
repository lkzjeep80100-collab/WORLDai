from pathlib import Path
import hashlib
import tempfile

from bootstrap import build_components
from service import BridgeService

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for name in (
        "core-identity", "core-memory", "core-runtime", "core-permissions",
        "core-tools", "core-router", "core-orchestrator",
        "core-bridge", "core-android", "docs",
    ):
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "workspace").mkdir(parents=True, exist_ok=True)
    target = root / "workspace" / "bridge-edit.txt"
    target.write_text("before", encoding="utf-8")

    components = build_components(root)
    try:
        service = BridgeService(components, actor="external:test-agent")
        health = service.health()
        assert health["service"] == "CORE Bridge"
        assert health["actor"] == "external:test-agent"
        print("BRIDGE HEALTH: OK")

        tools = {item["name"]: item for item in service.tools()}
        assert tools["project.status"]["bridge_direct"] is True
        assert tools["file.read"]["bridge_direct"] is True
        assert tools["file.write"]["bridge_direct"] is True
        assert tools["android.ui.action"]["bridge_direct"] is True
        assert tools["android.screen.observe"]["bridge_direct"] is True
        print("REGISTERED TOOL DISCOVERY: OK")

        direct = service.execute_tool("project.status", {})
        assert direct["status"] == "COMPLETED"
        assert direct["permission"] == "ALLOW"
        assert direct["memory_record_id"]
        assert direct["result"]["project"] == "WORLDai"
        assert components.runtime.lifecycle.state.value == "LISTEN"
        print("LOW-RISK RPC -> PERMISSION -> VERIFY -> REMEMBER: OK")

        old_sha = hashlib.sha256(target.read_bytes()).hexdigest()
        edit = service.execute_tool("file.write", {
            "path": "workspace/bridge-edit.txt",
            "content": "after",
            "expected_sha256": old_sha,
        })
        assert edit["status"] == "COMPLETED"
        assert edit["permission"] == "ALLOW"
        assert target.read_text(encoding="utf-8") == "after"
        assert edit["result"]["backup"]
        print("EXTERNAL AGENT CONTROLLED CODE/FILE WRITE: OK")

        message = service.message("Donne-moi l’état du projet WORLDai")
        assert message["status"] == "COMPLETED"
        assert message["tool"] == "project.status"
        assert message["memory_record_id"]
        print("EXTERNAL AGENT MESSAGE -> CORE LOOP: OK")
    finally:
        components.close()

print("BRIDGE SERVICE: PASS")
