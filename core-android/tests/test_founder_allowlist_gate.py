from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-android" / "src",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
    ROOT / "core-runtime" / "src",
):
    sys.path.insert(0, str(path))

from android_tools import register_android_tools
from audit import AuditLog
from executor import ToolExecutor, ToolStatus
from founder_mode import set_allowed_android_packages
from interaction_tools import register_interaction_tools
from lifecycle import CoreState
from permissions import PermissionEngine
from registry import ToolRegistry
from runtime import CoreRuntime


class FakeADB:
    def __init__(self, package: str = "com.allowed.app"):
        self.package = package

    def current_package(self):
        return self.package


class FakeController:
    def __init__(self):
        self.adb = FakeADB()
        self.launched = []

    def launch_package(self, package):
        self.launched.append(package)
        self.adb.package = package


def plan(runtime):
    if runtime.lifecycle.state == CoreState.LISTEN:
        runtime.transition(CoreState.THINK)
        runtime.transition(CoreState.PLAN)


def build_executor(tmp, controller):
    registry = ToolRegistry()
    register_android_tools(registry, controller, tmp)
    register_interaction_tools(registry, controller, tmp)
    runtime = CoreRuntime()
    runtime.start()
    executor = ToolExecutor(
        registry=registry,
        permissions=PermissionEngine(tmp / "auth.jsonl"),
        runtime=runtime,
        audit=AuditLog(tmp / "audit.jsonl"),
    )
    return executor, runtime


with tempfile.TemporaryDirectory() as tmpdir:
    tmp = Path(tmpdir)
    controller = FakeController()
    executor, runtime = build_executor(tmp, controller)

    plan(runtime)
    blocked = executor.execute(
        "android.app.open",
        arguments={"package": "com.bankapp.mobile"},
    )
    assert blocked.status == ToolStatus.FAILED, blocked.status
    assert "allowlist" in str(blocked.error).lower()
    assert controller.launched == []
    plan(runtime)
    blocked = executor.execute(
        "interaction.open",
        arguments={
            "kind": "package",
            "target_package": "com.android.messaging",
        },
    )
    assert blocked.status == ToolStatus.FAILED, blocked.status
    assert "allowlist" in str(blocked.error).lower()
    assert controller.launched == []
    set_allowed_android_packages(tmp, ["com.allowed.app"])

    plan(runtime)
    opened = executor.execute(
        "android.app.open",
        arguments={"package": "com.allowed.app"},
    )
    assert opened.status == ToolStatus.COMPLETED, opened.status
    assert controller.launched == ["com.allowed.app"]
    controller.adb.package = "com.allowed.app"
    plan(runtime)
    opened = executor.execute(
        "interaction.open",
        arguments={
            "kind": "package",
            "target_package": "com.allowed.app",
        },
    )
    assert opened.status == ToolStatus.COMPLETED, opened.status
    plan(runtime)
    still_blocked = executor.execute(
        "android.app.open",
        arguments={"package": "com.other.app"},
    )
    assert still_blocked.status == ToolStatus.FAILED, still_blocked.status
    assert "com.other.app" not in controller.launched

print("test_founder_allowlist_gate: ALL PASSED")
