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
from paypal_tools import PayPalPayoutClient

WEBHOOK_URL = (
    "https://worldai-cj-diagnostics-production.up.railway.app"
    "/paypal/webhook"
)

os.environ["CORE_PAYPAL_MODE"] = "sandbox"
os.environ["CORE_PAYPAL_CLIENT_ID"] = "client"
os.environ["CORE_PAYPAL_CLIENT_SECRET"] = "secret"
os.environ["CORE_PAYPAL_WEBHOOK_URL"] = WEBHOOK_URL
os.environ.pop("CORE_PAYPAL_WEBHOOK_ID", None)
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
existing = False


def fake_urlopen(request, timeout=0):
    requests.append({
        "url": request.full_url,
        "method": request.get_method(),
        "body": request.data,
    })
    if request.full_url.endswith("/v1/oauth2/token"):
        return FakeResponse({"access_token": "TOKEN"})
    if request.full_url.endswith("/v1/notifications/webhooks"):
        if request.get_method() == "GET":
            webhooks = []
            if existing:
                webhooks = [{"id": "WH-EXISTING", "url": WEBHOOK_URL}]
            return FakeResponse({"webhooks": webhooks})
        if request.get_method() == "POST":
            body = json.loads(request.data.decode("utf-8"))
            assert body["url"] == WEBHOOK_URL
            names = {item["name"] for item in body["event_types"]}
            assert names == {
                "PAYMENT.CAPTURE.COMPLETED",
                "PAYMENT.CAPTURE.PENDING",
                "PAYMENT.CAPTURE.DENIED",
            }
            return FakeResponse({
                "id": "WH-CREATED",
                "url": WEBHOOK_URL,
            })
    raise AssertionError(request.full_url)


paypal_tools.urlopen = fake_urlopen
client = PayPalPayoutClient()
created = client.ensure_webhook()
assert created["created"] is True
assert created["webhook_id"] == "WH-CREATED"
assert client.webhook_id == "WH-CREATED"
assert sum(
    1 for item in requests
    if item["method"] == "POST"
    and item["url"].endswith("/v1/notifications/webhooks")
) == 1

requests.clear()
existing = True
client.webhook_id = None
reused = client.ensure_webhook()
assert reused["created"] is False
assert reused["webhook_id"] == "WH-EXISTING"
assert client.webhook_id == "WH-EXISTING"
assert not any(
    item["method"] == "POST"
    and item["url"].endswith("/v1/notifications/webhooks")
    for item in requests
)

print("CORE PAYPAL WEBHOOK BOOTSTRAP: PASS")
