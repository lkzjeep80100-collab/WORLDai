from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen
import json
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-tools",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
):
    sys.path.insert(0, str(path))

from paypal_receipts import PayPalReceiptStore
from paypal_tools import PAYPAL_ACCOUNT
from paypal_webhook_server import CoreWebhookServer, WebhookHandler


class FakeClient:
    def status(self):
        return {
            "mode": "live",
            "configured": True,
            "webhook_configured": True,
            "merchant_id_configured": True,
        }

    def verify_webhook(self, headers, raw_body):
        event = json.loads(raw_body)
        return {
            "command": "paypal-webhook-verify",
            "service": "paypal",
            "account": PAYPAL_ACCOUNT,
            "mode": "live",
            "verification_status": "SUCCESS",
            "verified": True,
            "account_verified": True,
            "event_id": event["id"],
            "event_type": event["event_type"],
            "state": "PAID",
            "capture_id": "CAP-1",
            "order_id": "ORDER-1",
            "amount": "25.00",
            "currency": "EUR",
            "payee_email": PAYPAL_ACCOUNT,
            "merchant_id": "MID",
            "raw_event": event,
        }


with tempfile.TemporaryDirectory() as tmpdir:
    store = PayPalReceiptStore(Path(tmpdir) / "receipts")
    server = CoreWebhookServer(
        ("127.0.0.1", 0),
        WebhookHandler,
        FakeClient(),
        store,
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address

    with urlopen(f"http://{host}:{port}/health", timeout=3) as response:
        health = json.loads(response.read().decode("utf-8"))
        assert response.status == 200
        assert health["ok"] is True
        assert health["configured"] is True
        assert health["webhook_configured"] is True
    print("PAYPAL WEBHOOK HTTP HEALTH: OK")

    raw_body = json.dumps({
        "id": "WH-SERVER-1",
        "event_type": "PAYMENT.CAPTURE.COMPLETED",
        "resource": {},
    }, separators=(",", ":")).encode("utf-8")

    def send():
        request = Request(
            f"http://{host}:{port}/paypal/webhook",
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "paypal-transmission-id": "T-1",
            },
            method="POST",
        )
        with urlopen(request, timeout=3) as response:
            return (
                response.status,
                json.loads(response.read().decode("utf-8")),
            )


    status, first = send()
    assert status == 200
    assert first["ok"] is True
    assert first["state"] == "PAID"
    assert first["duplicate"] is False
    assert len(store.list_receipts()) == 1
    print("PAYPAL WEBHOOK HTTP VERIFIED RECEIPT: OK")

    status, second = send()
    assert status == 200
    assert second["duplicate"] is True
    assert len(store.list_receipts()) == 1
    print("PAYPAL WEBHOOK HTTP REPLAY IDEMPOTENT: OK")

    server.shutdown()
    server.server_close()
    thread.join(timeout=3)

print("CORE PAYPAL WEBHOOK SERVER: PASS")
