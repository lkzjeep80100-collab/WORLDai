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

from audit import AuditLog
from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from executor import ToolExecutor, ToolStatus
from interaction_tools import (
    INTERACTION_ACTION_SCOPE,
    INTERACTION_OBSERVE_SCOPE,
    INTERACTION_SERVICE,
    register_interaction_tools,
)
from lifecycle import CoreState
from permissions import Authorization, PermissionEngine, RiskLevel
from registry import ToolRegistry
from runtime import CoreRuntime
from ui_model import Bounds, UIHierarchy, UINode
class FakeADB:
    def __init__(self):
        self.package = "com.example"

    def current_package(self):
        return self.package


class FakeController:
    def __init__(self):
        self.adb = FakeADB()
        self.ui_text = "Continue"
        self.dom_text = "Login"
        self.calls = []

    def assert_foreground(self, expected_package):
        if self.adb.package != expected_package:
            raise PermissionError(
                f"wrong package: {self.adb.package} != {expected_package}"
            )
        return self.adb.package

    def inspect(self):
        return UIHierarchy([
            UINode(
                text=self.ui_text,
                content_desc="",
                resource_id="id/main",
                class_name="android.widget.TextView",
                package=self.adb.package,
                clickable=True,
                enabled=True,
                scrollable=False,
                bounds=Bounds(0, 0, 100, 100),
            )
        ])

    def tap_text(self, text, *, expected_package, exact=True):
        self.assert_foreground(expected_package)
        self.calls.append(("tap_text", text, exact))
        if text == "Continue":
            self.ui_text = "Next"
        elif text == "Break":
            self.ui_text = "Broken"
        return (50, 50)

    def tap(self, x, y, *, expected_package):
        self.assert_foreground(expected_package)
        self.calls.append(("tap", x, y))
        self.ui_text = "Tapped"

    def swipe(self, x1, y1, x2, y2, *, expected_package, duration_ms=300):
        self.assert_foreground(expected_package)
        self.calls.append(("swipe", x1, y1, x2, y2, duration_ms))
        self.ui_text = "Scrolled"
        return {"ok": True, "package_after": self.adb.package}

    def text(self, value, *, expected_package):
        self.assert_foreground(expected_package)
        self.calls.append(("text", value))
        self.ui_text = value

    def back(self, *, expected_package):
        self.assert_foreground(expected_package)
        self.calls.append(("back",))
        self.ui_text = "Continue"
        self.dom_text = "Login"

    def launch_package(self, package):
        self.calls.append(("launch", package))
        self.adb.package = package

    def launch_browser(self, url=None):
        self.calls.append(("browser", url))
        self.adb.package = "ai.world.core"
        self.dom_text = "Login"

    def browser_dom_snapshot(self, *, expected_package):
        self.assert_foreground(expected_package)
        return [{"id": "main", "text": self.dom_text}]

    def browser_dom_click(self, *, expected_package, by, selector):
        self.assert_foreground(expected_package)
        self.calls.append(("dom_click", by, selector))
        self.dom_text = "Dashboard"
        return {"clicked": True, "by": by, "selector": selector}

    def browser_dom_fill(
        self, *, expected_package, by, selector, value
    ):
        self.assert_foreground(expected_package)
        self.calls.append(("dom_fill", by, selector, value))
        self.dom_text = value
        return {"filled": True, "by": by, "selector": selector}
def plan(runtime):
    if runtime.lifecycle.state == CoreState.LISTEN:
        runtime.transition(CoreState.THINK)
        runtime.transition(CoreState.PLAN)


def install_scope(store, authority, *, action, package, scope):
    authorization = Authorization(
        action=action,
        actor="CORE",
        max_risk=RiskLevel.MODERATE_EXTERNAL,
        service=INTERACTION_SERVICE,
        destination=package,
        permission_scope=scope,
        granted_by="test-founder",
    )
    return store.install(authority.issue(authorization))


with tempfile.TemporaryDirectory() as tmpdir:
    tmp = Path(tmpdir)
    controller = FakeController()
    registry = ToolRegistry()
    register_interaction_tools(registry, controller, tmp)

    authority = AuthorizationAuthority.open_or_create(
        tmp / "authority.key"
    )
    auth_store = SignedAuthorizationStore(
        tmp / "authorizations.jsonl",
        authority=authority,
    )
    permissions = PermissionEngine(auth_store)
    runtime = CoreRuntime()
    runtime.start()
    executor = ToolExecutor(
        registry=registry,
        permissions=permissions,
        runtime=runtime,
        audit=AuditLog(tmp / "audit.jsonl"),
    )

    plan(runtime)
    from founder_mode import set_allowed_android_packages

    set_allowed_android_packages(tmp, ["com.example"])
    opened = executor.execute(
        "interaction.open",
        arguments={
            "kind": "package",
            "target_package": "com.example",
        },
        actor="CORE",
    )
    assert opened.status == ToolStatus.COMPLETED
    assert opened.output["after_package"] == "com.example"
    print("GENERAL PACKAGE SWITCH + FOREGROUND VERIFY: OK")
    install_scope(
        auth_store,
        authority,
        action="interaction.observe",
        package="com.example",
        scope=INTERACTION_OBSERVE_SCOPE,
    )
    plan(runtime)
    observed = executor.execute(
        "interaction.observe",
        arguments={
            "channel": "android",
            "expected_package": "com.example",
        },
        actor="CORE",
    )
    assert observed.status == ToolStatus.COMPLETED
    assert observed.output["package"] == "com.example"
    assert "Continue" in observed.output["visible_text"]
    assert len(observed.output["signature"]) == 64
    print("ANDROID STATE CAPTURE IS PACKAGE-SCOPED + HASHED: OK")

    install_scope(
        auth_store,
        authority,
        action="interaction.perform",
        package="com.example",
        scope=INTERACTION_ACTION_SCOPE,
    )
    plan(runtime)
    performed = executor.execute(
        "interaction.perform",
        arguments={
            "channel": "android",
            "expected_package": "com.example",
            "precondition": {
                "kind": "text_present",
                "value": "Continue",
                "exact": True,
            },
            "action": {
                "kind": "tap_text",
                "text": "Continue",
                "exact": True,
            },
            "postcondition": {
                "kind": "text_present",
                "value": "Next",
                "exact": True,
            },
        },
        actor="CORE",
    )
    assert performed.status == ToolStatus.COMPLETED
    assert performed.output["postcondition_met"] is True
    print("ANDROID PRECONDITION -> ACTION -> POSTCONDITION: OK")

    plan(runtime)
    native_atomic = executor.execute(
        "interaction.perform",
        arguments={
            "channel": "android",
            "expected_package": "com.example",
            "action": {
                "kind": "swipe",
                "x1": 50,
                "y1": 90,
                "x2": 50,
                "y2": 80,
                "duration_ms": 150,
            },
            "ensure_foreground": True,
            "postcondition": {
                "kind": "native_package_equals",
                "value": "com.example",
            },
        },
        actor="CORE",
    )
    assert native_atomic.status == ToolStatus.COMPLETED
    assert native_atomic.output["postcondition_met"] is True
    assert native_atomic.output["action_result"]["package_after"] == "com.example"
    print("NATIVE ATOMIC GESTURE PACKAGE VERIFICATION: OK")

    install_scope(
        auth_store,
        authority,
        action="interaction.observe",
        package="ai.world.core",
        scope=INTERACTION_OBSERVE_SCOPE,
    )
    controller.adb.package = "com.openai.chatgpt"
    plan(runtime)
    recovered_observe = executor.execute(
        "interaction.observe",
        arguments={
            "channel": "browser",
            "expected_package": "ai.world.core",
            "ensure_foreground": True,
            "settle_ms": 0,
        },
        actor="CORE",
    )
    assert recovered_observe.status == ToolStatus.COMPLETED
    assert recovered_observe.output["package"] == "ai.world.core"
    print("CORE BROWSER OBSERVE AUTO-FOREGROUND: OK")

    install_scope(
        auth_store,
        authority,
        action="interaction.perform",
        package="ai.world.core",
        scope=INTERACTION_ACTION_SCOPE,
    )
    controller.adb.package = "com.openai.chatgpt"
    plan(runtime)
    reversible_scroll = executor.execute(
        "interaction.perform",
        arguments={
            "channel": "android",
            "expected_package": "ai.world.core",
            "action": {
                "kind": "swipe",
                "x1": 50,
                "y1": 90,
                "x2": 50,
                "y2": 40,
                "duration_ms": 150,
            },
            "ensure_foreground": True,
            "postcondition": {
                "kind": "native_action_ok",
            },
        },
        actor="CORE",
    )
    assert reversible_scroll.status == ToolStatus.COMPLETED
    assert reversible_scroll.output["postcondition_met"] is True
    assert reversible_scroll.output["action_result"]["ok"] is True
    print("BOUNDED CORE BROWSER SWIPE DISPATCH PROOF: OK")

    controller.adb.package = "com.other"
    controller.ui_text = "Continue"
    plan(runtime)
    stale = executor.execute(
        "interaction.perform",
        arguments={
            "channel": "android",
            "expected_package": "com.example",
            "action": {
                "kind": "tap_text",
                "text": "Continue",
            },
            "postcondition": {
                "kind": "state_changed",
            },
        },
        actor="CORE",
    )
    assert stale.status == ToolStatus.FAILED
    assert "wrong package" in (stale.error or "")
    assert controller.ui_text == "Continue"
    print("STALE PLAN CANNOT ACT AFTER FOREGROUND PACKAGE CHANGE: OK")

    controller.adb.package = "com.example"
    controller.ui_text = "Continue"
    plan(runtime)
    recovered = executor.execute(
        "interaction.perform",
        arguments={
            "channel": "android",
            "expected_package": "com.example",
            "action": {
                "kind": "tap_text",
                "text": "Break",
            },
            "postcondition": {
                "kind": "text_present",
                "value": "Never",
                "exact": True,
            },
            "recovery": "back_once",
            "timeout_seconds": 0.2,
        },
        actor="CORE",
    )
    assert recovered.status == ToolStatus.FAILED
    assert recovered.error == "verification_failed"
    assert recovered.output["recovery_attempted"] is True
    assert recovered.output["recovery_met"] is True
    assert controller.ui_text == "Continue"
    print("FAILED POSTCONDITION RECOVERS BUT NEVER FALSE-SUCCEEDS: OK")
    controller.adb.package = "ai.world.core"
    install_scope(
        auth_store,
        authority,
        action="interaction.observe",
        package="ai.world.core",
        scope=INTERACTION_OBSERVE_SCOPE,
    )
    install_scope(
        auth_store,
        authority,
        action="interaction.perform",
        package="ai.world.core",
        scope=INTERACTION_ACTION_SCOPE,
    )

    plan(runtime)
    dom = executor.execute(
        "interaction.observe",
        arguments={
            "channel": "browser",
            "expected_package": "ai.world.core",
        },
        actor="CORE",
    )
    assert dom.status == ToolStatus.COMPLETED
    assert "Login" in dom.output["visible_text"]

    plan(runtime)
    click = executor.execute(
        "interaction.perform",
        arguments={
            "channel": "browser",
            "expected_package": "ai.world.core",
            "precondition": {
                "kind": "text_present",
                "value": "Login",
                "exact": True,
            },
            "action": {
                "kind": "dom_click",
                "by": "id",
                "selector": "login",
            },
            "postcondition": {
                "kind": "text_present",
                "value": "Dashboard",
                "exact": True,
            },
        },
        actor="CORE",
    )
    assert click.status == ToolStatus.COMPLETED
    assert click.output["postcondition_met"] is True
    print("CORE BROWSER DOM CLICK USES SAME VERIFIED CONTRACT: OK")

print("CORE VERIFIED ANDROID/WEB INTERACTION v0.14: PASS")
