from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
):
    sys.path.insert(0, str(path))

from local_tools import build_default_registry


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for name in (
        "core-identity",
        "core-memory",
        "core-runtime",
        "core-permissions",
        "core-tools",
        "core-router",
        "core-orchestrator",
        "docs",
    ):
        (root / name).mkdir()

    safe = root / "docs" / "hello.txt"
    safe.write_text("hello CORE", encoding="utf-8")
    (root / ".env").write_text("TOKEN=secret", encoding="utf-8")

    registry = build_default_registry(root)

    status = registry.get("project.status").handler({})
    assert status["all_expected_present"] is True
    print("PROJECT STATUS: OK")

    read = registry.get("file.read").handler({"path": "docs/hello.txt"})
    assert read["content"] == "hello CORE"
    print("SAFE FILE READ: OK")

    try:
        registry.get("file.read").handler({"path": "../outside.txt"})
    except PermissionError:
        print("PATH ESCAPE BLOCKED: OK")
    else:
        raise RuntimeError("file.read escaped project root")

    try:
        registry.get("file.read").handler({"path": ".env"})
    except PermissionError:
        print("SECRET FILE BLOCKED: OK")
    else:
        raise RuntimeError("file.read exposed .env")

print("LOCAL TOOLS: PASS")
