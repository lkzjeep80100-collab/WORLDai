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
        "core-bridge",
        "core-android",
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

    import hashlib
    old_sha = hashlib.sha256(safe.read_bytes()).hexdigest()
    written = registry.get("file.write").handler({
        "path": "docs/hello.txt",
        "content": "hello bridge",
        "expected_sha256": old_sha,
    })
    assert safe.read_text(encoding="utf-8") == "hello bridge"
    assert written["backup"]
    assert (root / written["backup"]).is_file()
    print("HASH-GUARDED FILE WRITE + BACKUP: OK")

    try:
        registry.get("file.write").handler({
            "path": "docs/hello.txt",
            "content": "blind overwrite",
        })
    except PermissionError:
        print("BLIND OVERWRITE BLOCKED: OK")
    else:
        raise RuntimeError("file.write accepted blind overwrite")

    canonical = root / "core-identity" / "canonical"
    canonical.mkdir()
    identity = canonical / "01_CORE_IDENTITY.md"
    identity.write_text("protected", encoding="utf-8")
    identity_sha = hashlib.sha256(identity.read_bytes()).hexdigest()
    try:
        registry.get("file.write").handler({
            "path": "core-identity/canonical/01_CORE_IDENTITY.md",
            "content": "changed",
            "expected_sha256": identity_sha,
        })
    except PermissionError:
        print("CANONICAL WRITE BLOCKED: OK")
    else:
        raise RuntimeError("file.write modified canonical identity")

    made = registry.get("directory.create").handler({"path": "docs/generated"})
    assert made["created"] is True and (root / "docs/generated").is_dir()
    created = registry.get("file.write").handler({
        "path": "docs/generated/example.txt",
        "content": "new file",
    })
    assert created["created"] is True
    print("CONTROLLED DIRECTORY + FILE CREATE: OK")

print("LOCAL TOOLS: PASS")
