from __future__ import annotations

from pathlib import Path
from typing import Any

from permissions import RiskLevel
from registry import ToolDefinition, ToolRegistry
from verification import VerificationResult


MAX_READ_CHARS = 100_000
SENSITIVE_NAMES = {
    ".env",
    "id_rsa",
    "id_ed25519",
    "credentials.json",
    "secrets.json",
    "token.json",
}
SENSITIVE_SUFFIXES = {".jks", ".keystore", ".p12", ".pfx", ".pem", ".key"}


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
    lowered = {part.lower() for part in rel.parts}
    name = path.name.lower()

    if ".git" in lowered or "secrets" in lowered:
        raise PermissionError("sensitive/internal path is not readable by file.read")
    if name in SENSITIVE_NAMES or path.suffix.lower() in SENSITIVE_SUFFIXES:
        raise PermissionError("credential-like file is not readable by file.read")
    if name.startswith(".env."):
        raise PermissionError("environment secret file is not readable by file.read")


def build_default_registry(project_root: str | Path) -> ToolRegistry:
    root = Path(project_root).resolve()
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
