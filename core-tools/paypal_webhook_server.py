#!/usr/bin/env python3
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core-tools" / "src"))

from paypal_receipts import PayPalReceiptStore, persist_verified_webhook
from paypal_tools import PayPalBackendUnavailable, PayPalPayoutClient


MAX_BODY_BYTES = 1024 * 1024
LISTEN_PATH = "/paypal/webhook"


def process_webhook(
    client: PayPalPayoutClient,
    store: PayPalReceiptStore,
    headers: dict[str, Any],
    raw_body: str,
) -> dict[str, Any]:
    result = client.verify_webhook(headers, raw_body)
    saved, duplicate = persist_verified_webhook(store, result)
    return {
        "verified": bool(result.get("verified")),
        "account_verified": bool(result.get("account_verified")),
        "event_id": result.get("event_id"),
        "event_type": result.get("event_type"),
        "state": result.get("state"),
        "receipt_saved": saved,
        "duplicate": duplicate,
    }


class WebhookHandler(BaseHTTPRequestHandler):
    server_version = "COREPayPalWebhook/0.23"

    def _json(
        self,
        status: int,
        payload: dict[str, Any],
    ) -> None:
        data = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write(
            f"[paypal-webhook] {self.address_string()} "
            + (fmt % args)
            + "\n"
        )

    def do_GET(self) -> None:
        if self.path != "/health":
            self._json(404, {"ok": False})
            return
        status = self.server.paypal_client.status()
        self._json(200, {
            "ok": True,
            "service": "paypal",
            "mode": status["mode"],
            "configured": status["configured"],
            "webhook_configured": status["webhook_configured"],
            "merchant_id_configured": status["merchant_id_configured"],
        })


    def do_POST(self) -> None:
        if self.path != LISTEN_PATH:
            self._json(404, {"ok": False})
            return
        content_type = self.headers.get("Content-Type", "")
        if "application/json" not in content_type.lower():
            self._json(415, {"ok": False, "error": "json_required"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._json(400, {"ok": False, "error": "bad_length"})
            return
        if length <= 0 or length > MAX_BODY_BYTES:
            self._json(413, {"ok": False, "error": "body_size"})
            return
        raw_bytes = self.rfile.read(length)
        try:
            raw_body = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            self._json(400, {"ok": False, "error": "utf8_required"})
            return

        headers = {key: value for key, value in self.headers.items()}
        try:
            result = process_webhook(
                self.server.paypal_client,
                self.server.receipt_store,
                headers,
                raw_body,
            )
        except PayPalBackendUnavailable:
            self._json(503, {"ok": False, "error": "paypal_not_configured"})
            return
        except ValueError:
            self._json(400, {"ok": False, "error": "invalid_webhook"})
            return
        except RuntimeError:
            self._json(502, {"ok": False, "error": "paypal_verification_failed"})
            return

        if not result["verified"]:
            self._json(400, {
                "ok": False,
                "verified": False,
                "state": result["state"],
            })
            return
        self._json(200, {
            "ok": True,
            "verified": True,
            "account_verified": result["account_verified"],
            "event_id": result["event_id"],
            "state": result["state"],
            "duplicate": result["duplicate"],
        })


class CoreWebhookServer(ThreadingHTTPServer):
    def __init__(
        self,
        address: tuple[str, int],
        handler,
        paypal_client: PayPalPayoutClient,
        receipt_store: PayPalReceiptStore,
    ) -> None:
        super().__init__(address, handler)
        self.paypal_client = paypal_client
        self.receipt_store = receipt_store


def main() -> int:
    host = os.environ.get("CORE_PAYPAL_WEBHOOK_HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    receipt_dir = Path(
        os.environ.get(
            "CORE_PAYPAL_RECEIPT_DIR",
            str(ROOT / "core-tools" / "state" / "paypal-receipts"),
        )
    )
    paypal_client = PayPalPayoutClient()
    if (
        paypal_client.configured
        and not paypal_client.webhook_id
        and paypal_client.webhook_url
    ):
        bootstrap = paypal_client.ensure_webhook()
        print(
            "CORE PayPal webhook bootstrap "
            f"created={bootstrap['created']} ready=true",
            flush=True,
        )

    server = CoreWebhookServer(
        (host, port),
        WebhookHandler,
        paypal_client,
        PayPalReceiptStore(receipt_dir),
    )
    print(
        f"CORE PayPal webhook listener http://{host}:{port}{LISTEN_PATH}",
        flush=True,
    )
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
