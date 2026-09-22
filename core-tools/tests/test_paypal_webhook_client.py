from datetime import datetime, timezone
from pathlib import Path
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
):
    sys.path.insert(0, str(path))

import paypal_tools
from paypal_tools import PAYPAL_ACCOUNT, PayPalPayoutClient


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return self.payload

requests = []


def fake_urlopen(request, timeout=0):
    body = request.data or b""
    requests.append({
        "url": request.full_url,
        "body": body,
        "headers": dict(request.header_items()),
    })
    if request.full_url.endswith("/v1/oauth2/token"):
        return FakeResponse({"access_token": "TEST-TOKEN"})
    if request.full_url.endswith(
        "/v1/notifications/verify-webhook-signature"
    ):
        return FakeResponse({"verification_status": "SUCCESS"})
    raise AssertionError(request.full_url)


os.environ["CORE_PAYPAL_MODE"] = "sandbox"
os.environ["CORE_PAYPAL_CLIENT_ID"] = "client"
os.environ["CORE_PAYPAL_CLIENT_SECRET"] = "secret"
os.environ["CORE_PAYPAL_WEBHOOK_ID"] = "WH-ID"
paypal_tools.urlopen = fake_urlopen

raw_body = (
    '{"id":"WH-EVENT-1","event_type":"PAYMENT.CAPTURE.COMPLETED",'
    '"resource":{"id":"CAP-1","status":"COMPLETED","final_capture":true,'
    '"payee":{"email_address":"' + PAYPAL_ACCOUNT + '","merchant_id":"MID"},'
    '"amount":{"value":"25.00","currency_code":"EUR"},'
    '"supplementary_data":{"related_ids":{"order_id":"ORDER-1"}}}}'
)
headers = {
    "paypal-transmission-id": "T-1",
    "paypal-transmission-time": datetime.now(
        timezone.utc
    ).isoformat().replace("+00:00", "Z"),
    "paypal-cert-url": (
        "https://api.sandbox.paypal.com/v1/notifications/certs/CERT-1"
    ),
    "paypal-auth-algo": "SHA256withRSA",
    "paypal-transmission-sig": "SIG-1",
}
client = PayPalPayoutClient()
result = client.verify_webhook(headers, raw_body)

assert result["verified"] is True
assert result["state"] == "PAID"
assert result["account_verified"] is True
assert result["capture_id"] == "CAP-1"
assert result["order_id"] == "ORDER-1"
assert len(requests) == 2

verify_request = requests[1]
assert verify_request["url"].endswith(
    "/v1/notifications/verify-webhook-signature"
)
verify_body = verify_request["body"]
assert b'"webhook_id":"WH-ID"' in verify_body
assert b'"transmission_id":"T-1"' in verify_body
assert (
    b'"webhook_event":' + raw_body.encode("utf-8")
) in verify_body
print("PAYPAL WEBHOOK POSTBACK PRESERVES RAW EVENT: OK")
print("PAYPAL VERIFIED COMPLETED CAPTURE -> PAID: OK")
print("CORE PAYPAL WEBHOOK CLIENT: PASS")
