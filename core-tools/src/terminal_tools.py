from __future__ import annotations

from pathlib import Path
from typing import Any
import subprocess
import sys
import hashlib

from permissions import RiskLevel
from registry import ToolDefinition, ToolRegistry
from verification import VerificationResult

MAX_OUTPUT_CHARS = 100_000
MAX_STDERR_CHARS = 10_000

def register_terminal_tools(registry: ToolRegistry, project_root: str | Path) -> None:
    root = Path(project_root).resolve()

    def safe_target(rel: Any) -> tuple[str, Path]:
        if not isinstance(rel, str) or not rel.strip() or Path(rel).is_absolute():
            raise ValueError("path must be a non-empty project-relative path")
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError as exc:
            raise PermissionError("path escapes WORLDai project root") from exc
        return rel, target

    def run_fixed(command: list[str], *, timeout: int = 15) -> subprocess.CompletedProcess[str]:
        return subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=timeout, check=False)

    def project_find(args: dict[str, Any]) -> dict[str, Any]:
        allowed = {"path", "maxdepth", "type"}
        unknown = set(args) - allowed
        if unknown:
            raise ValueError(f"unsupported terminal.project_find arguments: {sorted(unknown)}")
        rel, target = safe_target(args.get("path", "."))
        depth = args.get("maxdepth", 3)
        if not isinstance(depth, int) or not 1 <= depth <= 6:
            raise ValueError("maxdepth must be between 1 and 6")
        kind = args.get("type", "f")
        if kind not in {"f", "d"}:
            raise ValueError("type must be f or d")
        completed = run_fixed(["find", str(target), "-maxdepth", str(depth), "-type", kind])
        return {"command": "find", "path": rel, "exit_code": completed.returncode,
                "stdout": completed.stdout[:MAX_OUTPUT_CHARS], "stderr": completed.stderr[:MAX_STDERR_CHARS]}

    def verify_find(args: dict[str, Any], result: Any) -> VerificationResult:
        ok = isinstance(result, dict) and result.get("command") == "find" and result.get("path") == args.get("path", ".") and result.get("exit_code") == 0
        return VerificationResult(ok=ok, detail="Allowlisted project find completed successfully" if ok else "Project find verification failed")

    registry.register(ToolDefinition(
        name="terminal.project_find",
        description="Run only the allowlisted find command inside WORLDai; no shell string or arbitrary executable is accepted.",
        risk=RiskLevel.OBSERVATION,
        affected_systems=("WORLDai", "termux"),
        handler=project_find,
        verifier=verify_find,
    ))

    def git_status(args: dict[str, Any]) -> dict[str, Any]:
        if args:
            raise ValueError("terminal.git_status accepts no arguments")
        completed = run_fixed(["git", "status", "--short", "--branch"])
        return {"command": "git-status", "path": ".", "exit_code": completed.returncode,
                "stdout": completed.stdout[:MAX_OUTPUT_CHARS], "stderr": completed.stderr[:MAX_STDERR_CHARS]}

    def verify_git_status(args: dict[str, Any], result: Any) -> VerificationResult:
        ok = isinstance(result, dict) and result.get("command") == "git-status" and result.get("exit_code") == 0
        return VerificationResult(ok=ok, detail="Read-only git status completed successfully" if ok else "Git status verification failed")

    registry.register(ToolDefinition(
        name="terminal.git_status",
        description="Read WORLDai git branch and working-tree status using fixed argv; no mutation and no arbitrary git arguments.",
        risk=RiskLevel.OBSERVATION,
        affected_systems=("WORLDai", "termux", "git"),
        handler=git_status,
        verifier=verify_git_status,
    ))

    def python_test(args: dict[str, Any]) -> dict[str, Any]:
        allowed = {"path"}
        unknown = set(args) - allowed
        if unknown:
            raise ValueError(f"unsupported terminal.python_test arguments: {sorted(unknown)}")
        rel, target = safe_target(args.get("path"))
        if not target.is_file() or target.suffix != ".py":
            raise ValueError("path must identify an existing Python test file")
        if "tests" not in target.relative_to(root).parts or not target.name.startswith("test_"):
            raise PermissionError("only repository test_*.py files under a tests directory may execute")
        completed = run_fixed([sys.executable, str(target)], timeout=45)
        return {"command": "python-test", "path": rel, "exit_code": completed.returncode,
                "stdout": completed.stdout[:MAX_OUTPUT_CHARS], "stderr": completed.stderr[:MAX_STDERR_CHARS]}

    def verify_python_test(args: dict[str, Any], result: Any) -> VerificationResult:
        ok = isinstance(result, dict) and result.get("command") == "python-test" and result.get("path") == args.get("path") and result.get("exit_code") == 0
        return VerificationResult(ok=ok, detail="Allowlisted repository Python test passed" if ok else "Repository Python test failed")

    def test_permission_context(args: dict[str, Any]) -> dict[str, Any]:
        _, target = safe_target(args.get("path"))
        return {
            "service": "local-python",
            "destination": target.relative_to(root).as_posix(),
            "permission_scope": "python-test-sha256:" + hashlib.sha256(target.read_bytes()).hexdigest(),
        }

    registry.register(ToolDefinition(
        name="terminal.python_test",
        description="Execute a repository Python test with device privileges; requires scoped sensitive-code authorization, not a sandbox.",
        risk=RiskLevel.SENSITIVE,
        permission_context=test_permission_context,
        affected_systems=("WORLDai", "termux", "tests"),
        handler=python_test,
        verifier=verify_python_test,
    ))

    def python_compile(args: dict[str, Any]) -> dict[str, Any]:
        allowed = {"path"}
        unknown = set(args) - allowed
        if unknown:
            raise ValueError(f"unsupported terminal.python_compile arguments: {sorted(unknown)}")
        rel, target = safe_target(args.get("path"))
        if not target.is_file() or target.suffix != ".py":
            raise ValueError("path must identify an existing Python source file")
        try:
            source = target.read_text(encoding="utf-8")
            compile(source, str(target), "exec")
        except (SyntaxError, UnicodeError) as exc:
            return {"command": "python-compile", "path": rel, "exit_code": 1,
                    "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"[:MAX_STDERR_CHARS]}
        return {"command": "python-compile", "path": rel, "exit_code": 0,
                "stdout": "", "stderr": ""}

    def verify_python_compile(args: dict[str, Any], result: Any) -> VerificationResult:
        ok = isinstance(result, dict) and result.get("command") == "python-compile" and result.get("path") == args.get("path") and result.get("exit_code") == 0
        return VerificationResult(ok=ok, detail="Python source compiled successfully" if ok else "Python compile check failed")

    registry.register(ToolDefinition(
        name="terminal.python_compile",
        description="Syntax-check one existing Python source file inside WORLDai using compile without execution or bytecode writes.",
        risk=RiskLevel.OBSERVATION,
        affected_systems=("WORLDai", "termux", "python"),
        handler=python_compile,
        verifier=verify_python_compile,
    ))

    def git_diff_check(args: dict[str, Any]) -> dict[str, Any]:
        if args:
            raise ValueError("terminal.git_diff_check accepts no arguments")
        completed = run_fixed(["git", "diff", "--check"])
        return {"command": "git-diff-check", "path": ".", "exit_code": completed.returncode,
                "stdout": completed.stdout[:MAX_OUTPUT_CHARS], "stderr": completed.stderr[:MAX_STDERR_CHARS]}

    def verify_git_diff_check(args: dict[str, Any], result: Any) -> VerificationResult:
        ok = isinstance(result, dict) and result.get("command") == "git-diff-check" and result.get("exit_code") == 0
        return VerificationResult(ok=ok, detail="Git diff whitespace check passed" if ok else "Git diff whitespace check failed")

    registry.register(ToolDefinition(
        name="terminal.git_diff_check",
        description="Run fixed read-only git diff --check for WORLDai working-tree validation.",
        risk=RiskLevel.OBSERVATION,
        affected_systems=("WORLDai", "termux", "git"),
        handler=git_diff_check,
        verifier=verify_git_diff_check,
    ))

    def git_cached_diff_check(args: dict[str, Any]) -> dict[str, Any]:
        if args:
            raise ValueError("terminal.git_cached_diff_check accepts no arguments")
        completed = run_fixed(["git", "diff", "--cached", "--check"])
        return {"command": "git-cached-diff-check", "path": ".", "exit_code": completed.returncode,
                "stdout": completed.stdout[:MAX_OUTPUT_CHARS], "stderr": completed.stderr[:MAX_STDERR_CHARS]}

    def verify_git_cached_diff_check(args: dict[str, Any], result: Any) -> VerificationResult:
        ok = isinstance(result, dict) and result.get("command") == "git-cached-diff-check" and result.get("exit_code") == 0
        return VerificationResult(ok=ok, detail="Cached git diff whitespace check passed" if ok else "Cached git diff whitespace check failed")

    registry.register(ToolDefinition(
        name="terminal.git_cached_diff_check",
        description="Run fixed read-only git diff --cached --check before committing staged WORLDai changes.",
        risk=RiskLevel.OBSERVATION,
        affected_systems=("WORLDai", "termux", "git"),
        handler=git_cached_diff_check,
        verifier=verify_git_cached_diff_check,
    ))

    def git_stage(args: dict[str, Any]) -> dict[str, Any]:
        if set(args) != {"paths"}:
            raise ValueError("terminal.git_stage requires exactly paths")
        paths = args["paths"]
        if not isinstance(paths, list) or not 1 <= len(paths) <= 50:
            raise ValueError("paths must be a list containing 1 to 50 files")
        normalized: list[str] = []
        for item in paths:
            _, target = safe_target(item)
            if not target.is_file():
                raise ValueError("git_stage paths must identify existing files")
            rel = target.relative_to(root).as_posix()
            if rel in normalized:
                raise ValueError("duplicate git_stage path")
            normalized.append(rel)
        completed = run_fixed(["git", "add", "--", *normalized])
        return {"command": "git-stage", "paths": normalized, "exit_code": completed.returncode,
                "stdout": completed.stdout[:MAX_OUTPUT_CHARS], "stderr": completed.stderr[:MAX_STDERR_CHARS]}

    def verify_git_stage(args: dict[str, Any], result: Any) -> VerificationResult:
        ok = isinstance(result, dict) and result.get("command") == "git-stage" and result.get("exit_code") == 0
        return VerificationResult(ok=ok, detail="Selected WORLDai files staged successfully" if ok else "Git stage failed")

    registry.register(ToolDefinition(
        name="terminal.git_stage",
        description="Stage only an explicit bounded list of existing WORLDai files; arbitrary git arguments are rejected.",
        risk=RiskLevel.REVERSIBLE,
        affected_systems=("WORLDai", "termux", "git"),
        handler=git_stage,
        verifier=verify_git_stage,
    ))

    def git_commit(args: dict[str, Any]) -> dict[str, Any]:
        if set(args) != {"message"}:
            raise ValueError("terminal.git_commit requires exactly message")
        message = args["message"]
        if not isinstance(message, str) or not message.strip() or len(message) > 160:
            raise ValueError("commit message must be 1 to 160 characters")
        if any(ord(ch) < 32 for ch in message):
            raise ValueError("commit message cannot contain control characters")
        completed = run_fixed(["git", "commit", "-m", message])
        return {"command": "git-commit", "message": message, "exit_code": completed.returncode,
                "stdout": completed.stdout[:MAX_OUTPUT_CHARS], "stderr": completed.stderr[:MAX_STDERR_CHARS]}

    def verify_git_commit(args: dict[str, Any], result: Any) -> VerificationResult:
        ok = isinstance(result, dict) and result.get("command") == "git-commit" and result.get("message") == args.get("message") and result.get("exit_code") == 0
        return VerificationResult(ok=ok, detail="Local WORLDai git commit created" if ok else "Git commit failed")

    registry.register(ToolDefinition(
        name="terminal.git_commit",
        description="Create one local git commit from the already staged WORLDai index using a bounded commit message.",
        risk=RiskLevel.REVERSIBLE,
        affected_systems=("WORLDai", "termux", "git"),
        handler=git_commit,
        verifier=verify_git_commit,
    ))

    def git_push_main(args: dict[str, Any]) -> dict[str, Any]:
        if args:
            raise ValueError("terminal.git_push_main accepts no arguments")
        completed = run_fixed(["git", "push", "origin", "main"], timeout=45)
        return {"command": "git-push-main", "destination": "origin/main", "exit_code": completed.returncode,
                "stdout": completed.stdout[:MAX_OUTPUT_CHARS], "stderr": completed.stderr[:MAX_STDERR_CHARS]}

    def verify_git_push_main(args: dict[str, Any], result: Any) -> VerificationResult:
        ok = isinstance(result, dict) and result.get("command") == "git-push-main" and result.get("destination") == "origin/main" and result.get("exit_code") == 0
        return VerificationResult(ok=ok, detail="WORLDai main pushed to origin" if ok else "Git push failed")

    registry.register(ToolDefinition(
        name="terminal.git_push_main",
        description="Push only the current WORLDai main branch to origin/main; no force, ref or remote arguments are accepted.",
        risk=RiskLevel.MODERATE_EXTERNAL,
        permission_context=lambda args: {
            "service": "git",
            "destination": "origin/main",
            "permission_scope": "push-main",
        },
        affected_systems=("WORLDai", "termux", "git", "GitHub"),
        handler=git_push_main,
        verifier=verify_git_push_main,
    ))

    def runtime_reload_request(args: dict[str, Any]) -> dict[str, Any]:
        if args:
            raise ValueError("terminal.runtime_reload_request accepts no arguments")
        request = root / "core-android" / "state" / "runtime-v02.reload"
        temp = request.with_suffix(".reload.tmp")
        temp.write_text("reload\n", encoding="utf-8")
        temp.replace(request)
        return {"command": "runtime-reload-request", "requested": request.is_file()}

    def verify_runtime_reload_request(args: dict[str, Any], result: Any) -> VerificationResult:
        ok = isinstance(result, dict) and result.get("command") == "runtime-reload-request" and result.get("requested") is True
        return VerificationResult(ok=ok, detail="Controlled runtime reload requested" if ok else "Runtime reload request failed")

    registry.register(ToolDefinition(
        name="terminal.runtime_reload_request",
        description="Request a controlled CORE daemon self-reload via a fixed sentinel; no shell or arbitrary process arguments.",
        risk=RiskLevel.REVERSIBLE,
        affected_systems=("WORLDai", "termux", "runtime"),
        handler=runtime_reload_request,
        verifier=verify_runtime_reload_request,
    ))
