from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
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

    def create_payment_link(self, args):
        return {
            "command": "paypal-payment-link-create",
            "service": "paypal",
            "account": PAYPAL_ACCOUNT,
            "mode": "live",
            "resource_id": "PLB-TEST123",
            "payment_link": "https://www.paypal.com/ncp/payment/PLB-TEST123",
            "status": "ACTIVE",
            "amount": "25.00 EUR",
            "name": args["name"],
            "reference": args["reference"],
            "active": True,
        }

    def get_payment_link(self, resource_id):
        return {
            "command": "paypal-payment-link-get",
            "service": "paypal",
            "account": PAYPAL_ACCOUNT,
            "mode": "live",
            "resource_id": resource_id,
            "payment_link": "https://www.paypal.com/ncp/payment/PLB-TEST123",
            "status": "ACTIVE",
            "integration_mode": "LINK",
            "type": "BUY_NOW",
            "reusable": "MULTIPLE",
            "active": True,
        }

    def create_payout(self, args):
        raise RuntimeError("not used in receive test")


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

    create_args = {
        "amount": "25",
        "currency": "EUR",
        "name": "Studio Shorts - 1 Short",
        "description": "Montage vidéo courte",
        "reference": "studio-shorts-25eur",
    }
    create_def = registry.get("finance.paypal.receive.link.create")
    context = create_def.permission_context(create_args)
    assert context["service"] == "paypal"
    assert context["account"] == PAYPAL_ACCOUNT
    assert context["destination"] == PAYPAL_ACCOUNT
    assert context["amount"] == "25.00 EUR"

    grant = Authorization(
        action="finance.paypal.receive.link.create",
        actor="CORE",
        max_risk=RiskLevel.MODERATE_EXTERNAL,
        amount="25.00 EUR",
        destination=PAYPAL_ACCOUNT,
        service="paypal",
        permission_scope="paypal-live-receive-link-create",
        account=PAYPAL_ACCOUNT,
        max_uses=1,
        strategic_objective="authorized-paypal-receive-payment",
        granted_by="test",
    )
    store.install(authority.issue(grant))

    plan(runtime)
    created = executor.execute(
        "finance.paypal.receive.link.create",
        arguments=create_args,
    )
    assert created.status == ToolStatus.COMPLETED
    assert created.output["active"] is True
    assert created.output["resource_id"] == "PLB-TEST123"
    assert created.output["payment_link"].startswith("https://")
    print("PAYPAL RECEIVE LINK CREATE PIPELINE: OK")

    plan(runtime)
    read_back = executor.execute(
        "finance.paypal.receive.link.get",
        arguments={"resource_id": "PLB-TEST123"},
    )
    assert read_back.status == ToolStatus.COMPLETED
    assert read_back.output["status"] == "ACTIVE"
    assert "paid" not in read_back.output
    print("PAYPAL LINK READ DOES NOT CLAIM PAYMENT RECEIVED: OK")

print("CORE PAYPAL RECEIVE PAYMENT LINKS: PASS")
