from pathlib import Path
import json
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
from authorization_store import SignedAuthorizationStore
from authority import AuthorizationAuthority
from executor import ToolExecutor, ToolStatus
from lifecycle import CoreState
from paypal_receipts import PayPalReceiptStore
import os

os.environ.setdefault("CORE_PAYPAL_ACCOUNT", "loveluna8069@gmail.com")

from paypal_tools import PAYPAL_ACCOUNT, register_paypal_tools
from permissions import PermissionEngine
from registry import ToolRegistry
from runtime import CoreRuntime


class FakeWebhookClient:
    mode = "live"

    def status(self):
        return {
            "command": "paypal-status",
            "service": "paypal",
            "account": PAYPAL_ACCOUNT,
            "mode": "live",
            "configured": True,
            "webhook_configured": True,
            "merchant_id_configured": True,
            "credentials_source": "test",
        }

    def verify_webhook(self, headers, raw_body):
        event = json.loads(raw_body)
        resource = event["resource"]
        payee = resource["payee"]
        email = payee.get("email_address")
        account_verified = email == PAYPAL_ACCOUNT
        event_type = event["event_type"]
        state = "UNBOUND"
        if account_verified:
            if event_type == "PAYMENT.CAPTURE.COMPLETED":
                state = "PAID"
            elif event_type == "PAYMENT.CAPTURE.PENDING":
                state = "PENDING"
            elif event_type == "PAYMENT.CAPTURE.DENIED":
                state = "DENIED"
            else:
                state = "VERIFIED_IGNORED"
        return {
            "command": "paypal-webhook-verify",
            "service": "paypal",
            "account": PAYPAL_ACCOUNT,
            "mode": "live",
            "verification_status": "SUCCESS",
            "verified": True,
            "account_verified": account_verified,
            "event_id": event["id"],
            "event_type": event_type,
            "state": state,
            "capture_id": resource.get("id"),
            "order_id": "ORDER-1",
            "amount": resource["amount"]["value"],
            "currency": resource["amount"]["currency_code"],
            "payee_email": email,
            "merchant_id": payee.get("merchant_id"),
            "raw_event": event,
        }

    def create_payment_link(self, args):
        raise RuntimeError("not used")

    def get_payment_link(self, resource_id):
        raise RuntimeError("not used")

    def create_payout(self, args):
        raise RuntimeError("not used")


def plan(runtime):
    if runtime.lifecycle.state == CoreState.LISTEN:
        runtime.transition(CoreState.THINK)
        runtime.transition(CoreState.PLAN)


def event(event_id, event_type, payee_email):
    status = (
        "COMPLETED"
        if event_type == "PAYMENT.CAPTURE.COMPLETED"
        else event_type.rsplit(".", 1)[-1]
    )
    return json.dumps({
        "id": event_id,
        "event_type": event_type,
        "resource": {
            "id": "CAPTURE-1",
            "status": status,
            "final_capture": True,
            "payee": {
                "email_address": payee_email,
                "merchant_id": "MERCHANT-1",
            },
            "amount": {
                "value": "25.00",
                "currency_code": "EUR",
            },
            "supplementary_data": {
                "related_ids": {"order_id": "ORDER-1"}
            },
        },
    }, separators=(",", ":"))


with tempfile.TemporaryDirectory() as tmpdir:
    tmp = Path(tmpdir)
    authority = AuthorizationAuthority.open_or_create(tmp / "authority.key")
    auth_store = SignedAuthorizationStore(
        tmp / "authorizations.jsonl",
        authority=authority,
    )
    permissions = PermissionEngine(auth_store)
    runtime = CoreRuntime(tmp / "events.jsonl")
    runtime.start()
    registry = ToolRegistry()
    receipt_store = PayPalReceiptStore(tmp / "receipts")
    register_paypal_tools(
        registry,
        FakeWebhookClient(),
        receipt_store=receipt_store,
    )
    executor = ToolExecutor(
        registry=registry,
        permissions=permissions,
        runtime=runtime,
        audit=AuditLog(tmp / "audit.jsonl"),
    )

    args = {
        "headers": {"paypal-transmission-id": "T-1"},
        "raw_body": event(
            "WH-PAID-1",
            "PAYMENT.CAPTURE.COMPLETED",
            PAYPAL_ACCOUNT,
        ),
    }
    plan(runtime)
    first = executor.execute(
        "finance.paypal.receive.webhook.verify",
        arguments=args,
    )
    assert first.status == ToolStatus.COMPLETED
    assert first.output["state"] == "PAID"
    assert first.output["receipt_saved"] is True
    assert first.output["duplicate"] is False
    print("VERIFIED PAYPAL CAPTURE -> PAID RECEIPT: OK")

    plan(runtime)
    duplicate = executor.execute(
        "finance.paypal.receive.webhook.verify",
        arguments=args,
    )
    assert duplicate.status == ToolStatus.COMPLETED
    assert duplicate.output["duplicate"] is True
    assert len(receipt_store.list_receipts()) == 1
    print("PAYPAL EVENT REPLAY IS IDEMPOTENT: OK")

    plan(runtime)
    lookup = executor.execute(
        "finance.paypal.receive.receipt.get",
        arguments={"event_id": "WH-PAID-1"},
    )
    assert lookup.status == ToolStatus.COMPLETED
    assert lookup.output["found"] is True
    assert lookup.output["receipt"]["state"] == "PAID"
    assert lookup.output["receipt"]["amount"] == "25.00"
    print("VERIFIED PAYPAL RECEIPT READBACK: OK")

    unbound_args = {
        "headers": {"paypal-transmission-id": "T-2"},
        "raw_body": event(
            "WH-OTHER-1",
            "PAYMENT.CAPTURE.COMPLETED",
            "other@example.com",
        ),
    }
    plan(runtime)
    unbound = executor.execute(
        "finance.paypal.receive.webhook.verify",
        arguments=unbound_args,
    )
    assert unbound.status == ToolStatus.COMPLETED
    assert unbound.output["verified"] is True
    assert unbound.output["account_verified"] is False
    assert unbound.output["state"] == "UNBOUND"
    assert receipt_store.get("WH-OTHER-1")["state"] == "UNBOUND"
    print("WRONG PAYEE CAN NEVER BECOME PAID: OK")

print("CORE PAYPAL VERIFIED WEBHOOK RECEIPTS: PASS")
