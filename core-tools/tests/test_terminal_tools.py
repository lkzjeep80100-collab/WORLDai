from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT / "core-tools" / "src", ROOT / "core-permissions" / "src"):
    sys.path.insert(0, str(path))

from local_tools import build_default_registry
from terminal_tools import register_terminal_tools
from permissions import RiskLevel

registry = build_default_registry(ROOT)
register_terminal_tools(registry, ROOT)

expected = {
    "terminal.project_find": RiskLevel.OBSERVATION,
    "terminal.git_status": RiskLevel.OBSERVATION,
    "terminal.python_test": RiskLevel.SENSITIVE,
    "terminal.python_compile": RiskLevel.OBSERVATION,
    "terminal.git_diff_check": RiskLevel.OBSERVATION,
    "terminal.git_cached_diff_check": RiskLevel.OBSERVATION,
    "terminal.git_stage": RiskLevel.REVERSIBLE,
    "terminal.git_commit": RiskLevel.REVERSIBLE,
    "terminal.git_push_main": RiskLevel.MODERATE_EXTERNAL,
    "terminal.runtime_reload_request": RiskLevel.REVERSIBLE,
}
for name, risk in expected.items():
    assert registry.get(name).risk == risk, (name, registry.get(name).risk)

find_tool = registry.get("terminal.project_find")
result = find_tool.handler({"path": "core-android", "maxdepth": 1, "type": "f"})
assert result["exit_code"] == 0 and "core-android" in result["stdout"]
assert find_tool.verifier({"path": "core-android", "maxdepth": 1, "type": "f"}, result).ok

for bad in (
    {"path": "/etc"}, {"path": "../"},
    {"path": "core-android", "maxdepth": 99},
    {"path": "core-android", "shell": "rm -rf /"},
):
    try:
        find_tool.handler(bad)
    except (ValueError, PermissionError):
        pass
    else:
        raise AssertionError(f"unsafe arguments accepted: {bad}")

status = registry.get("terminal.git_status")
s = status.handler({})
assert s["exit_code"] == 0 and status.verifier({}, s).ok
try:
    status.handler({"arg": "--porcelain"})
except ValueError:
    pass
else:
    raise AssertionError("git_status accepted arguments")

diff = registry.get("terminal.git_diff_check")
g = diff.handler({})
assert g["exit_code"] == 0 and diff.verifier({}, g).ok
try:
    diff.handler({"arg": "--cached"})
except ValueError:
    pass
else:
    raise AssertionError("git_diff_check accepted arguments")

compile_tool = registry.get("terminal.python_compile")
c = compile_tool.handler({"path": "core-tools/src/terminal_tools.py"})
assert c["exit_code"] == 0 and compile_tool.verifier({"path": "core-tools/src/terminal_tools.py"}, c).ok
for bad in ({"path": "/etc/passwd"}, {"path": "../x.py"}, {"path": "README.md"}):
    try:
        compile_tool.handler(bad)
    except (ValueError, PermissionError):
        pass
    else:
        raise AssertionError(f"python_compile accepted unsafe path: {bad}")

reload_tool = registry.get("terminal.runtime_reload_request")
try:
    reload_tool.handler({"command": "anything"})
except ValueError:
    pass
else:
    raise AssertionError("runtime reload accepted arguments")

print("TERMINAL TOOLS SECURITY/REGISTRY: PASS")

# Exercise the execution boundary without executing arbitrary fixture code.
from unittest.mock import patch
import subprocess

cached = registry.get("terminal.git_cached_diff_check")
stage = registry.get("terminal.git_stage")
commit = registry.get("terminal.git_commit")
push = registry.get("terminal.git_push_main")

with patch("terminal_tools.subprocess.run") as run:
    run.return_value = subprocess.CompletedProcess([], 0, "", "")
    result = cached.handler({})
    assert cached.verifier({}, result).ok
    assert run.call_args.args[0] == ["git", "diff", "--cached", "--check"]

with tempfile.TemporaryDirectory(dir=ROOT) as folder:
    target = Path(folder) / "stage-me.txt"
    target.write_text("safe\n", encoding="utf-8")
    rel = target.relative_to(ROOT).as_posix()
    with patch("terminal_tools.subprocess.run") as run:
        run.return_value = subprocess.CompletedProcess([], 0, "", "")
        result = stage.handler({"paths": [rel]})
        assert stage.verifier({"paths": [rel]}, result).ok
        assert run.call_args.args[0] == ["git", "add", "--", rel]
    with patch("terminal_tools.subprocess.run") as run:
        for bad in (
            {"paths": ["../outside.txt"]},
            {"paths": ["/etc/passwd"]},
            {"paths": [rel, rel]},
            {"paths": [rel], "arg": "--all"},
        ):
            try:
                stage.handler(bad)
            except (ValueError, PermissionError):
                pass
            else:
                raise AssertionError(f"unsafe git_stage arguments accepted: {bad}")
        run.assert_not_called()

with patch("terminal_tools.subprocess.run") as run:
    run.return_value = subprocess.CompletedProcess([], 0, "[main abc123] test", "")
    result = commit.handler({"message": "test bounded commit"})
    assert commit.verifier({"message": "test bounded commit"}, result).ok
    assert run.call_args.args[0] == ["git", "commit", "-m", "test bounded commit"]
    try:
        commit.handler({"message": "bad\nmessage"})
    except ValueError:
        pass
    else:
        raise AssertionError("git_commit accepted control characters")

with patch("terminal_tools.subprocess.run") as run:
    run.return_value = subprocess.CompletedProcess([], 0, "", "")
    result = push.handler({})
    assert push.verifier({}, result).ok
    assert run.call_args.args[0] == ["git", "push", "origin", "main"]
    assert run.call_args.kwargs["timeout"] == 45
    context = push.permission_context({})
    assert context == {
        "service": "git",
        "destination": "origin/main",
        "permission_scope": "push-main",
    }
    try:
        push.handler({"force": True})
    except ValueError:
        pass
    else:
        raise AssertionError("git_push_main accepted arguments")
print("TERMINAL GIT MUTATION BOUNDARY: PASS")

test_tool = registry.get("terminal.python_test")
with tempfile.TemporaryDirectory(dir=ROOT) as folder:
    base = Path(folder)
    (base / "tests").mkdir()
    target = base / "tests" / "test_probe.py"
    target.write_text("raise RuntimeError('must not execute')\n")
    rel = target.relative_to(ROOT).as_posix()
    with patch("terminal_tools.subprocess.run") as run:
        run.return_value = subprocess.CompletedProcess([], 0, "ok", "")
        result = test_tool.handler({"path": rel})
        assert test_tool.verifier({"path": rel}, result).ok
        assert run.call_args.args[0] == [sys.executable, str(target)]
        assert run.call_args.kwargs["timeout"] == 45
        run.return_value = subprocess.CompletedProcess([], 1, "", "failed")
        assert not test_tool.verifier({"path": rel}, test_tool.handler({"path": rel})).ok
    before = test_tool.permission_context({"path": rel})
    target.write_text("pass\n")
    after = test_tool.permission_context({"path": rel})
    assert before["permission_scope"] != after["permission_scope"]
    assert after["destination"] == rel
    ordinary = base / "test_outside_tests.py"
    ordinary.write_text("pass\n")
    with patch("terminal_tools.subprocess.run") as run:
        for bad in ({"path": "../outside.py"}, {"path": "/etc/passwd"},
                    {"path": ordinary.relative_to(ROOT).as_posix()},
                    {"path": rel, "command": "anything"}):
            try:
                test_tool.handler(bad)
            except (ValueError, PermissionError):
                pass
            else:
                raise AssertionError(f"unsafe test arguments accepted: {bad}")
        run.assert_not_called()
print("TERMINAL PYTHON EXECUTION BOUNDARY: PASS")
