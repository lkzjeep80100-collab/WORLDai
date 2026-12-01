from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
    ROOT / "core-runtime" / "src",
):
    sys.path.insert(0, str(path))

from audit import AuditLog
from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from executor import ToolExecutor, ToolStatus
from lifecycle import CoreState
import os

os.environ.setdefault("CORE_PAYPAL_ACCOUNT", "loveluna8069@gmail.com")

from paypal_tools import PAYPAL_ACCOUNT, register_paypal_tools
from permissions import Authorization, PermissionEngine, RiskLevel
from registry import ToolRegistry
from runtime import CoreRuntime


class FakePayPalClient:
    mode = "live"

    def status(self):
        return {
            "command": "paypal-status",
            "service": "paypal",
            "account": PAYPAL_ACCOUNT,
            "mode": "live",
            "configured": True,
            "credentials_source": "test",
        }

    def create_payout(self, args):
        return {
            "command": "paypal-payout",
            "service": "paypal",
            "account": PAYPAL_ACCOUNT,
            "mode": "live",
            "amount": "10.00 EUR",
            "destination": args["destination"],
            "reference": args["reference"],
            "payout_batch_id": "TEST-BATCH-1",
            "batch_status": "PENDING",
            "accepted": True,
        }


def plan(runtime):
    if runtime.lifecycle.state == CoreState.LISTEN:
        runtime.transition(CoreState.THINK)
        runtime.transition(CoreState.PLAN)


with tempfile.TemporaryDirectory() as tmpdir:
    tmp = Path(tmpdir)
    authority = AuthorizationAuthority.open_or_create(tmp / "authority.key")
    store = SignedAuthorizationStore(
        tmp / "authorizations.jsonl",
        authority=authority,
    )
    permissions = PermissionEngine(store)
    runtime = CoreRuntime(tmp / "events.jsonl")
    runtime.start()
    registry = ToolRegistry()
    register_paypal_tools(registry, FakePayPalClient())
    executor = ToolExecutor(
        registry=registry,
        permissions=permissions,
        runtime=runtime,
        audit=AuditLog(tmp / "audit.jsonl"),
    )

    arguments = {
        "amount": "10",
        "currency": "EUR",
        "destination": "recipient@example.com",
        "reference": "core-main-test-001",
    }
    plan(runtime)
    blocked = executor.execute(
        "finance.paypal.payout",
        arguments=arguments,
    )
    assert blocked.status == ToolStatus.PERMISSION_REQUIRED
    runtime.transition(CoreState.LISTEN)

    authorization = Authorization(
        action="finance.paypal.payout",
        max_risk=RiskLevel.SENSITIVE,
        amount="10.00 EUR",
        destination="recipient@example.com",
        service="paypal",
        permission_scope="paypal-live-payout",
        account=PAYPAL_ACCOUNT,
        irreversible=True,
        strategic_objective="authorized-paypal-financial-operation",
        max_uses=1,
        granted_by="test",
    )
    authorization_id = store.install(authority.issue(authorization))

    plan(runtime)
    paid = executor.execute(
        "finance.paypal.payout",
        arguments=arguments,
    )
    assert paid.status == ToolStatus.COMPLETED
    assert paid.output["payout_batch_id"] == "TEST-BATCH-1"
    entry = store.get(authorization_id)
    assert entry is not None
    assert entry.use_count == 1
    print("PAYPAL ONE-SHOT PAYOUT EXECUTED ONCE: OK")

    plan(runtime)
    exhausted = executor.execute(
        "finance.paypal.payout",
        arguments=arguments,
    )
    assert exhausted.status == ToolStatus.PERMISSION_REQUIRED
    print("PAYPAL ONE-SHOT GRANT CANNOT REPLAY: OK")

    other_account = Authorization(
        action="finance.paypal.payout",
        max_risk=RiskLevel.SENSITIVE,
        amount="10.00 EUR",
        destination="recipient@example.com",
        service="paypal",
        permission_scope="paypal-live-payout",
        account="other@example.com",
        irreversible=True,
        max_uses=1,
        granted_by="test",
    )
    store.install(authority.issue(other_account))
    request_context = registry.get(
        "finance.paypal.payout"
    ).permission_context(arguments)
    assert request_context["account"] == PAYPAL_ACCOUNT
    assert request_context["service"] == "paypal"
    print("PAYPAL TOOL CANNOT RETARGET SERVICE OR ACCOUNT: OK")

print("CORE PAYPAL MAIN-COMPATIBLE TOOL: PASS")
