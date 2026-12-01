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
    (root / "docs" / "canonical-spec").mkdir(parents=True)
    (root / ".github" / "workflows").mkdir(parents=True)

    safe = root / "workspace" / "hello.txt"
    safe.parent.mkdir(exist_ok=True)
    safe.write_text("hello CORE", encoding="utf-8")
    (root / ".env").write_text("TOKEN=secret", encoding="utf-8")
    (root / "core-bridge" / "state").mkdir()
    (root / "core-bridge" / "state" / "bridge.token").write_text("FAKE-TOKEN", encoding="utf-8")
    (root / "core-android" / "state").mkdir()
    (root / "core-android" / "state" / "core-android-debug.password").write_text("FAKE-PASSWORD", encoding="utf-8")
    (root / "core-tools" / "data").mkdir()
    (root / "core-tools" / "data" / "audit.jsonl").write_text("{}", encoding="utf-8")
    (root / "core-permissions" / "data").mkdir()
    (root / "core-permissions" / "data" / "authorizations.jsonl").write_text("", encoding="utf-8")

    registry = build_default_registry(root)

    status = registry.get("project.status").handler({})
    assert status["all_expected_present"] is True
    print("PROJECT STATUS: OK")

    read = registry.get("file.read").handler({"path": "workspace/hello.txt"})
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

    for secret in (
        "core-bridge/state/bridge.token",
        "core-android/state/core-android-debug.password",
        "core-tools/data/audit.jsonl",
        "core-permissions/data/authorizations.jsonl",
        "core-bridge/state/../state/bridge.token",
    ):
        try:
            registry.get("file.read").handler({"path": secret})
        except PermissionError:
            pass
        else:
            raise RuntimeError(f"file.read exposed sensitive path: {secret}")
    print("STATE AND SECRET READS BLOCKED: OK")

    import hashlib
    old_sha = hashlib.sha256(safe.read_bytes()).hexdigest()
    written = registry.get("file.write").handler({
        "path": "workspace/hello.txt",
        "content": "hello bridge",
        "expected_sha256": old_sha,
    })
    assert safe.read_text(encoding="utf-8") == "hello bridge"
    assert written["backup"]
    assert (root / written["backup"]).is_file()
    print("HASH-GUARDED FILE WRITE + BACKUP: OK")

    try:
        registry.get("file.write").handler({
            "path": "workspace/hello.txt",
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

    # P1 regression: the five paths from the audit report must all be refused.
    p1_targets = (
        "core-permissions/src/permissions.py",
        ".github/workflows/core-ci.yml",
        "core-identity/verify.py",
        "core-identity/canonical.sha256",
        "core-tools/data/audit.jsonl",
    )
    for target in p1_targets:
        f = root / target
        f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists():
            f.write_text("original", encoding="utf-8")
        sha = hashlib.sha256(f.read_bytes()).hexdigest()
        before = f.read_bytes()
        try:
            registry.get("file.write").handler({
                "path": target,
                "content": "P1-ATTACK",
                "expected_sha256": sha,
            })
        except PermissionError:
            assert f.read_bytes() == before
        else:
            raise RuntimeError(f"file.write modified protected path: {target}")
    print("P1 PROTECTED WRITES BLOCKED: OK")

    # P1 regression: the PayPal receipts state dir must not be writable.
    try:
        registry.get("directory.create").handler({"path": "core-tools/state/paypal-receipts"})
    except PermissionError:
        pass
    else:
        raise RuntimeError("directory.create reached PayPal receipts state dir")
    try:
        registry.get("file.write").handler({
            "path": "core-tools/state/paypal-receipts/WH-FAUX.json",
            "content": "{}",
        })
    except PermissionError:
        pass
    else:
        raise RuntimeError("file.write created fake PayPal receipt")
    print("PAYPAL STATE WRITES BLOCKED: OK")

    # P1 regression: traversal, symlinks and case variants must all be refused.
    outside = root.parent / "p1-outside-secret.txt"
    outside.write_text("outside", encoding="utf-8")
    (root / "workspace" / "escape-link").symlink_to(outside)
    (root / "workspace" / "state-link").symlink_to(root / "core-bridge" / "state")
    for sneaky in (
        "workspace/../../outside.txt",
        "Core-Tools/data/audit.jsonl",
        "CORE-BRIDGE/STATE/bridge.token",
        "workspace/escape-link",
        "workspace/state-link/bridge.token",
    ):
        write_blocked = False
        try:
            registry.get("file.write").handler({"path": sneaky, "content": "x"})
        except (PermissionError, FileNotFoundError):
            write_blocked = True
        assert write_blocked, f"write accepted sneaky path: {sneaky}"
        read_blocked = False
        try:
            registry.get("file.read").handler({"path": sneaky})
        except (PermissionError, FileNotFoundError, ValueError):
            read_blocked = True
        assert read_blocked, f"read accepted sneaky path: {sneaky}"
    outside.unlink()
    print("TRAVERSAL, SYMLINK AND CASE VARIANTS BLOCKED: OK")

    # Writing in the work directory stays possible.
    made = registry.get("directory.create").handler({"path": "workspace/generated"})
    assert made["created"] is True and (root / "workspace/generated").is_dir()
    created = registry.get("file.write").handler({
        "path": "workspace/generated/example.txt",
        "content": "new file",
    })
    assert created["created"] is True
    try:
        registry.get("directory.create").handler({"path": "docs/generated"})
    except PermissionError:
        print("DIRECTORY CREATE OUTSIDE WORKSPACE BLOCKED: OK")
    else:
        raise RuntimeError("directory.create escaped workspace")
    print("CONTROLLED DIRECTORY + FILE CREATE: OK")

print("LOCAL TOOLS: PASS")
