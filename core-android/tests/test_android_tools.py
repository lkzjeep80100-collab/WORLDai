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

from android_tools import (
    ANDROID_OBSERVE_SCOPE,
    ANDROID_UI_SCOPE,
    ANDROID_UI_SERVICE,
    register_android_tools,
)
from audit import AuditLog
from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from executor import ToolExecutor, ToolStatus
from lifecycle import CoreState
from permissions import (
    Authorization,
    PermissionEngine,
    RiskLevel,
)
from registry import ToolRegistry
from runtime import CoreRuntime
from ui_model import Bounds, UIHierarchy, UINode


class FakeADB:
    def __init__(self):
        self.package = "com.example"

    def current_package(self):
        return self.package

class FakeObservation:
    def as_dict(self):
        return {
            "serial": "SERIAL",
            "package": "com.example",
            "screenshot_path": "screen.png",
            "screenshot_sha256": "a" * 64,
            "hierarchy_path": "window.xml",
            "node_count": 1,
            "visible_count": 1,
            "clickable_count": 1,
        }


class FakeController:
    def __init__(self):
        self.adb = FakeADB()
        self.calls = []
        self.screen_version = 0

    def observe(self, label="core"):
        self.calls.append(("observe", label))
        return FakeObservation()

    def inspect(self):
        return UIHierarchy(
            [
                UINode(
                    text=(
                        "Continue"
                        if self.screen_version == 0
                        else "Next"
                    ),
                    content_desc="",
                    resource_id="id/continue",
                    class_name="android.widget.Button",
                    package="com.example",
                    clickable=True,
                    enabled=True,
                    scrollable=False,
                    bounds=Bounds(0, 0, 100, 100),
                )
            ]
        )

    def assert_foreground(self, expected_package):
        if self.adb.package != expected_package:
            raise PermissionError("wrong package")
        return self.adb.package

    def launch_package(self, package):
        self.calls.append(("launch", package))
        self.adb.package = package

    def tap(self, x, y, expected_package):
        self.assert_foreground(expected_package)
        self.calls.append(("tap", x, y))
        self.screen_version += 1

    def tap_text(self, text, expected_package, exact=True):
        self.assert_foreground(expected_package)
        self.calls.append(("tap_text", text, exact))
        return (50, 50)

    def swipe(
        self,
        x1,
        y1,
        x2,
        y2,
        expected_package,
        duration_ms=300,
    ):
        self.assert_foreground(expected_package)
        self.calls.append(("swipe", x1, y1, x2, y2, duration_ms))

    def text(self, value, expected_package):
        self.assert_foreground(expected_package)
        self.calls.append(("text", value))


def plan(runtime):
    if runtime.lifecycle.state == CoreState.LISTEN:
        runtime.transition(CoreState.THINK)
        runtime.transition(CoreState.PLAN)

with tempfile.TemporaryDirectory() as tmpdir:
    tmp = Path(tmpdir)
    registry = ToolRegistry()
    controller = FakeController()
    register_android_tools(registry, controller, tmp)

    authority = AuthorizationAuthority.open_or_create(
        tmp / "authority.key"
    )
    store = SignedAuthorizationStore(
        tmp / "authorizations.jsonl",
        authority=authority,
    )
    permissions = PermissionEngine(store)
    runtime = CoreRuntime()
    runtime.start()
    executor = ToolExecutor(
        registry=registry,
        permissions=permissions,
        runtime=runtime,
        audit=AuditLog(tmp / "audit.jsonl"),
    )

    plan(runtime)
    foreground = executor.execute("android.foreground.package")
    assert foreground.status == ToolStatus.COMPLETED
    assert foreground.output["package"] == "com.example"
    assert runtime.lifecycle.state == CoreState.LISTEN
    print("FOREGROUND PACKAGE OBSERVATION: OK")

    plan(runtime)
    observation_args = {"expected_package": "com.example"}
    observed_ask = executor.execute(
        "android.screen.observe",
        arguments=observation_args,
        actor="CORE",
    )
    assert observed_ask.status == ToolStatus.PERMISSION_REQUIRED
    assert runtime.lifecycle.state == CoreState.ASK
    assert not any(call[0] == "observe" for call in controller.calls)
    print("SCREEN CONTENT REQUIRES AUTHORIZATION: OK")

    observation_authorization = Authorization(
        action="android.screen.observe",
        actor="CORE",
        max_risk=RiskLevel.MODERATE_EXTERNAL,
        service=ANDROID_UI_SERVICE,
        destination="com.example",
        permission_scope=ANDROID_OBSERVE_SCOPE,
        granted_by="founder",
    )
    store.install(authority.issue(observation_authorization))
    observed = executor.execute(
        "android.screen.observe",
        arguments=observation_args,
        actor="CORE",
    )
    assert observed.status == ToolStatus.COMPLETED
    assert runtime.lifecycle.state == CoreState.LISTEN
    assert ("observe", "core") in controller.calls
    print("SIGNED PACKAGE-SCOPED SCREEN OBSERVATION: OK")

    plan(runtime)
    request_args = {
        "kind": "tap",
        "expected_package": "com.example",
        "x": 50,
        "y": 50,
    }
    asked = executor.execute(
        "android.ui.action",
        arguments=request_args,
        actor="CORE",
    )
    assert asked.status == ToolStatus.PERMISSION_REQUIRED
    assert runtime.lifecycle.state == CoreState.ASK
    assert not any(call[0] == "tap" for call in controller.calls)
    print("ANDROID UI ACTION REQUIRES AUTHORIZATION: OK")

    authorization = Authorization(
        action="android.ui.action",
        actor="CORE",
        max_risk=RiskLevel.MODERATE_EXTERNAL,
        service=ANDROID_UI_SERVICE,
        destination="com.example",
        permission_scope=ANDROID_UI_SCOPE,
        granted_by="founder",
    )
    store.install(authority.issue(authorization))

    allowed = executor.execute(
        "android.ui.action",
        arguments=request_args,
        actor="CORE",
    )
    assert allowed.status == ToolStatus.COMPLETED
    assert runtime.lifecycle.state == CoreState.LISTEN
    assert ("tap", 50, 50) in controller.calls
    assert allowed.output["ui_changed"] is True
    print("SIGNED PACKAGE-SCOPED UI ACTION + UI CHANGE: OK")

    plan(runtime)
    wrong_scope = executor.execute(
        "android.ui.action",
        arguments={
            "kind": "tap",
            "expected_package": "com.other",
            "x": 10,
            "y": 10,
        },
        actor="CORE",
    )
    assert wrong_scope.status == ToolStatus.PERMISSION_REQUIRED
    assert runtime.lifecycle.state == CoreState.ASK
    print("UI AUTHORIZATION DOES NOT EXPAND PACKAGE SCOPE: OK")

print("CORE ANDROID TOOLS: PASS")
