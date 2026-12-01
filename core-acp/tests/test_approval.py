from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-acp" / "src",
    ROOT / "core-permissions" / "src",
):
    sys.path.insert(0, str(path))

from approval import APPROVAL_MINUTES, ALLOWED_CONTEXT_FIELDS, FounderApproval
from permissions import RiskLevel


class FakeAuthority:
    def issue(self, authorization, *, expires_at):
        return {
            "authorization": authorization,
            "expires_at": expires_at,
        }


class FakeStore:
    def __init__(self) -> None:
        self.authority = FakeAuthority()
        self.installed: list[dict] = []

    def install(self, signed) -> str:
        self.installed.append(signed)
        return "auth-1"


class FakePermissions:
    def __init__(self, store) -> None:
        self.authorization_store = store


class FakeDefinition:
    def __init__(self, name, risk, context) -> None:
        self.name = name
        self.risk = risk
        self._context = context

    def permission_context(self, arguments) -> dict:
        return dict(self._context)


class FakeRegistry:
    def __init__(self, definition) -> None:
        self._definition = definition

    def get(self, tool):
        return self._definition


class Components:
    def __init__(self, registry, permissions) -> None:
        self.registry = registry
        self.permissions = permissions


def build(context=None, risk=RiskLevel.MODERATE_EXTERNAL, store=None):
    definition = FakeDefinition(
        "workflow.change",
        risk,
        context if context is not None else {"service": "service-A"},
    )
    authorization_store = store if store is not None else FakeStore()
    components = Components(
        FakeRegistry(definition),
        FakePermissions(authorization_store),
    )
    return FounderApproval(components), authorization_store


assert APPROVAL_MINUTES == 15
assert "irreversible" in ALLOWED_CONTEXT_FIELDS
print("CONSTANTS MATCH THE FOUNDER-CHAT-APPROVAL PROTOTYPE: OK")

approver, store = build()
authorization_id = approver.approve_once(
    "workflow.change",
    {"service": "service-A"},
    actor="external:acp",
)
assert authorization_id == "auth-1"
assert len(store.installed) == 1
signed = store.installed[0]
authorization = signed["authorization"]
assert authorization.granted_by == "founder-acp-approval"
assert authorization.action == "workflow.change"
assert authorization.actor == "external:acp"
assert authorization.max_risk == RiskLevel.MODERATE_EXTERNAL
assert authorization.service == "service-A"
assert authorization.irreversible is False
assert authorization.max_uses == 1
assert signed["expires_at"] is not None
print("HAPPY PATH INSTALLS SIGNED SHORT-EXPIRY SINGLE-USE GRANT: OK")

low_risk, _ = build(risk=RiskLevel.REVERSIBLE)
try:
    low_risk.approve_once("workflow.change", {}, actor="external:acp")
    raise AssertionError("expected PermissionError for risk level 1")
except PermissionError:
    pass
critical, _ = build(risk=RiskLevel.CRITICAL)
try:
    critical.approve_once("workflow.change", {}, actor="external:acp")
    raise AssertionError("expected PermissionError for risk level 4")
except PermissionError:
    pass
print("ONLY RISK LEVELS 2 AND 3 ARE ELIGIBLE: OK")

irreversible, _ = build(context={"irreversible": True})
try:
    irreversible.approve_once("workflow.change", {}, actor="external:acp")
    raise AssertionError("expected PermissionError for irreversible action")
except PermissionError:
    pass
print("IRREVERSIBLE ACTIONS ARE ALWAYS REFUSED: OK")

unknown_fields, _ = build(context={"service": "s", "wallet": "0xdead"})
try:
    unknown_fields.approve_once("workflow.change", {}, actor="external:acp")
    raise AssertionError("expected ValueError for unknown context fields")
except ValueError:
    pass
print("UNKNOWN MATERIAL FIELDS ARE REJECTED: OK")

no_store = FakeStore()
no_store.authority = None
storeless, _ = build(store=no_store)
storeless.permissions.authorization_store = None
try:
    storeless.approve_once("workflow.change", {}, actor="external:acp")
    raise AssertionError("expected RuntimeError without authorization store")
except RuntimeError:
    pass
print("MISSING SIGNED STORE FAILS LOUDLY: OK")

print("CORE ACP FOUNDER APPROVAL: ALL TESTS PASSED")
