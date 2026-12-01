from __future__ import annotations

from pathlib import Path
from typing import Any
import hashlib
import os
import shutil
import uuid

from permissions import RiskLevel
from registry import ToolDefinition, ToolRegistry
from verification import VerificationResult


MAX_READ_CHARS = 100_000
MAX_WRITE_CHARS = 500_000
WORK_DIR = "workspace"
SENSITIVE_NAMES = {
    ".env",
    "id_rsa",
    "id_ed25519",
    "credentials.json",
    "secrets.json",
    "token.json",
    "audit.jsonl",
    "authorizations.jsonl",
    "founder.authority.key",
}
SENSITIVE_SUFFIXES = {".jks", ".keystore", ".p12", ".pfx", ".pem", ".key", ".token", ".password", ".secret", ".authority"}
READ_BLOCKED_DIR_NAMES = {".git", "secrets", "state", "data"}


def _resolve_inside(root: Path, requested: str) -> Path:
    if not isinstance(requested, str) or not requested.strip():
        raise ValueError("path must be a non-empty relative path")

    candidate = Path(requested)
    if candidate.is_absolute():
        raise PermissionError("absolute paths are not allowed")

    resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise PermissionError("path escapes WORLDai project root") from exc
    return resolved


def _reject_sensitive(root: Path, path: Path) -> None:
    rel = path.relative_to(root)
    lowered_parts = [part.lower() for part in rel.parts]
    name = path.name.lower()

    if any(part in READ_BLOCKED_DIR_NAMES for part in lowered_parts):
        raise PermissionError("sensitive/internal path is not readable by file.read")
    if name in SENSITIVE_NAMES or path.suffix.lower() in SENSITIVE_SUFFIXES:
        raise PermissionError("credential-like file is not readable by file.read")
    if name.startswith(".env."):
        raise PermissionError("environment secret file is not readable by file.read")



PROTECTED_WRITE_PREFIXES = (
    ("core-identity",),
    ("core-permissions",),
    ("core-memory",),
    ("core-tools",),
    ("core-bridge",),
    ("core-runtime",),
    ("core-router",),
    ("core-orchestrator",),
    ("core-android",),
    ("core-acp",),
    ("docs",),
    (".github",),
)


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _reject_write_target(root: Path, path: Path) -> None:
    _reject_sensitive(root, path)
    rel = path.relative_to(root)
    parts = tuple(part.lower() for part in rel.parts)
    for prefix in PROTECTED_WRITE_PREFIXES:
        if parts[: len(prefix)] == prefix:
            raise PermissionError("protected CORE path is not writable by file.write")
    if not parts or parts[0] != WORK_DIR:
        raise PermissionError(
            f"file.write is restricted to the '{WORK_DIR}/' work directory"
        )


def _backup_existing(root: Path, path: Path) -> str:
    backup_dir = root / "core-tools" / "data" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"{uuid.uuid4().hex}.bak"
    shutil.copyfile(path, backup)
    return str(backup.relative_to(root))

def build_default_registry(project_root: str | Path) -> ToolRegistry:
    root = Path(project_root).resolve()
    (root / WORK_DIR).mkdir(exist_ok=True)
    registry = ToolRegistry()

    def project_status(args: dict[str, Any]) -> dict[str, Any]:
        if args:
            raise ValueError("project.status does not accept arguments")

        expected = {
            "identity": root / "core-identity",
            "memory": root / "core-memory",
            "runtime": root / "core-runtime",
            "permissions": root / "core-permissions",
            "tools": root / "core-tools",
            "router": root / "core-router",
            "orchestrator": root / "core-orchestrator",
            "bridge": root / "core-bridge",
            "android": root / "core-android",
            "docs": root / "docs",
        }
        organs = {name: path.is_dir() for name, path in expected.items()}
        return {
            "project": "WORLDai",
            "root": str(root),
            "organs": organs,
            "all_expected_present": all(organs.values()),
            "python_files": sum(1 for _ in root.rglob("*.py")),
        }

    def verify_project_status(_: dict[str, Any], result: Any) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and result.get("project") == "WORLDai"
            and isinstance(result.get("organs"), dict)
            and result.get("all_expected_present") is True
        )
        return VerificationResult(
            ok=ok,
            detail="Expected WORLDai organs present" if ok else "WORLDai organ check failed",
        )

    def file_read(args: dict[str, Any]) -> dict[str, Any]:
        allowed = {"path", "max_chars"}
        unknown = set(args) - allowed
        if unknown:
            raise ValueError(f"unsupported file.read arguments: {sorted(unknown)}")

        path = _resolve_inside(root, args.get("path", ""))
        _reject_sensitive(root, path)

        if not path.exists() or not path.is_file():
            raise FileNotFoundError(str(path.relative_to(root)))

        requested_limit = args.get("max_chars", MAX_READ_CHARS)
        if not isinstance(requested_limit, int) or requested_limit <= 0:
            raise ValueError("max_chars must be a positive integer")
        limit = min(requested_limit, MAX_READ_CHARS)

        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("file.read only supports UTF-8 text in v0.1") from exc

        truncated = len(text) > limit
        content = text[:limit]
        return {
            "path": str(path.relative_to(root)),
            "content": content,
            "chars": len(content),
            "truncated": truncated,
        }

    def verify_file_read(args: dict[str, Any], result: Any) -> VerificationResult:
        expected = args.get("path")
        ok = (
            isinstance(result, dict)
            and result.get("path") == expected
            and isinstance(result.get("content"), str)
            and isinstance(result.get("chars"), int)
        )
        return VerificationResult(
            ok=ok,
            detail="Read result matches requested project-relative path" if ok else "Read verification failed",
        )

    def directory_create(args: dict[str, Any]) -> dict[str, Any]:
        if set(args) != {"path"}:
            raise ValueError("directory.create requires exactly: path")
        path = _resolve_inside(root, args["path"])
        _reject_write_target(root, path)
        if path.exists():
            if path.is_dir():
                return {"path": str(path.relative_to(root)), "created": False}
            raise FileExistsError(str(path.relative_to(root)))
        parent = path.parent
        if not parent.exists() or not parent.is_dir():
            raise FileNotFoundError("parent directory must already exist in v0.1")
        path.mkdir()
        return {"path": str(path.relative_to(root)), "created": True}

    def verify_directory_create(args: dict[str, Any], result: Any) -> VerificationResult:
        path = _resolve_inside(root, args.get("path", ""))
        ok = (
            isinstance(result, dict)
            and result.get("path") == args.get("path")
            and path.is_dir()
        )
        return VerificationResult(
            ok=ok,
            detail="Directory exists at requested project-relative path" if ok else "Directory verification failed",
        )

    def file_write(args: dict[str, Any]) -> dict[str, Any]:
        allowed = {"path", "content", "expected_sha256"}
        unknown = set(args) - allowed
        if unknown:
            raise ValueError(f"unsupported file.write arguments: {sorted(unknown)}")
        if "path" not in args or "content" not in args:
            raise ValueError("file.write requires path and content")

        path = _resolve_inside(root, args["path"])
        _reject_write_target(root, path)
        content = args["content"]
        if not isinstance(content, str):
            raise ValueError("content must be a string")
        if len(content) > MAX_WRITE_CHARS:
            raise ValueError(f"content exceeds {MAX_WRITE_CHARS} characters")
        if not path.parent.exists() or not path.parent.is_dir():
            raise FileNotFoundError("parent directory must exist; use directory.create first")

        existed = path.exists()
        old_sha = None
        backup = None
        expected = args.get("expected_sha256")
        if existed:
            if not path.is_file():
                raise IsADirectoryError(str(path.relative_to(root)))
            old_raw = path.read_bytes()
            old_sha = _sha256_bytes(old_raw)
            if not isinstance(expected, str) or expected != old_sha:
                raise PermissionError("expected_sha256 is required and must match the current file")
            backup = _backup_existing(root, path)
        elif expected is not None:
            raise FileNotFoundError("expected_sha256 was supplied but target does not exist")

        raw = content.encode("utf-8")
        temp = path.parent / f".{path.name}.core-tmp-{uuid.uuid4().hex}"
        try:
            with temp.open("xb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, path)
        finally:
            if temp.exists():
                temp.unlink()

        return {
            "path": str(path.relative_to(root)),
            "created": not existed,
            "old_sha256": old_sha,
            "new_sha256": _sha256_bytes(raw),
            "backup": backup,
            "chars": len(content),
        }

    def verify_file_write(args: dict[str, Any], result: Any) -> VerificationResult:
        path = _resolve_inside(root, args.get("path", ""))
        if not path.is_file() or not isinstance(result, dict):
            return VerificationResult(ok=False, detail="Written file does not exist")
        actual = _sha256_bytes(path.read_bytes())
        ok = result.get("path") == args.get("path") and result.get("new_sha256") == actual
        return VerificationResult(
            ok=ok,
            detail="Written file hash matches verified result" if ok else "Write verification failed",
        )

    registry.register(
        ToolDefinition(
            name="directory.create",
            description=f"Create one directory inside the '{WORK_DIR}/' work directory when its parent already exists.",
            risk=RiskLevel.REVERSIBLE,
            affected_systems=("WORLDai", "local-filesystem"),
            handler=directory_create,
            verifier=verify_directory_create,
            permission_context=lambda args: {"destination": args.get("path")},
        )
    )

    registry.register(
        ToolDefinition(
            name="file.write",
            description=f"Create or atomically replace a UTF-8 file inside the '{WORK_DIR}/' work directory, with optimistic hash protection and local backup.",
            risk=RiskLevel.REVERSIBLE,
            affected_systems=("WORLDai", "local-filesystem"),
            handler=file_write,
            verifier=verify_file_write,
            permission_context=lambda args: {"destination": args.get("path")},
        )
    )

    registry.register(
        ToolDefinition(
            name="project.status",
            description="Inspect the local WORLDai project structure without changing it.",
            risk=RiskLevel.OBSERVATION,
            affected_systems=("WORLDai",),
            handler=project_status,
            verifier=verify_project_status,
        )
    )

    registry.register(
        ToolDefinition(
            name="file.read",
            description="Read a non-sensitive UTF-8 text file inside the WORLDai project root.",
            risk=RiskLevel.OBSERVATION,
            affected_systems=("WORLDai", "local-filesystem"),
            handler=file_read,
            verifier=verify_file_read,
        )
    )

    return registry
