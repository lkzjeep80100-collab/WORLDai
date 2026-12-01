from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import hashlib
import hmac
import json
import os
import tempfile


HMAC_FIELD = "hmac_sha256"
HMAC_KEY_ENV = "CORE_PAYPAL_RECEIPT_HMAC_KEY"


def load_receipt_hmac_key() -> str | None:
    key = os.environ.get(HMAC_KEY_ENV, "").strip()
    return key or None


@dataclass(frozen=True)
class PayPalReceipt:
    event_id: str
    event_type: str
    state: str
    capture_id: str | None
    order_id: str | None
    amount: str | None
    currency: str | None
    payee_email: str | None
    merchant_id: str | None
    verified: bool
    raw_event: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "state": self.state,
            "capture_id": self.capture_id,
            "order_id": self.order_id,
            "amount": self.amount,
            "currency": self.currency,
            "payee_email": self.payee_email,
            "merchant_id": self.merchant_id,
            "verified": self.verified,
            "raw_event": self.raw_event,
        }


class PayPalReceiptStore:
    def __init__(
        self,
        root: str | Path,
        hmac_key: str | None = None,
    ) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        if hmac_key is None:
            hmac_key = load_receipt_hmac_key()
        self.hmac_key = (hmac_key or "").strip() or None

    def _canonical_payload(
        self,
        payload: dict[str, Any],
    ) -> str:
        unsigned = {
            key: value for key, value in payload.items()
            if key != HMAC_FIELD
        }
        return json.dumps(
            unsigned,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    def _sign(self, payload: dict[str, Any]) -> str:
        assert self.hmac_key is not None
        return hmac.new(
            self.hmac_key.encode("utf-8"),
            self._canonical_payload(payload).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _verify(self, payload: dict[str, Any]) -> None:
        if self.hmac_key is None:
            return
        signature = payload.get(HMAC_FIELD)
        if not isinstance(signature, str) or not hmac.compare_digest(
            signature,
            self._sign(payload),
        ):
            raise ValueError(
                "PayPal receipt failed HMAC verification"
            )

    def _path(self, event_id: str) -> Path:
        safe = "".join(
            ch for ch in event_id
            if ch.isalnum() or ch in {"-", "_"}
        )
        if not safe or safe != event_id:
            raise ValueError("invalid PayPal event id")
        return self.root / f"{safe}.json"

    def get(self, event_id: str) -> dict[str, Any] | None:
        path = self._path(event_id)
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        self._verify(payload)
        return payload

    def save(self, receipt: PayPalReceipt) -> dict[str, Any]:
        path = self._path(receipt.event_id)
        existing = self.get(receipt.event_id)
        if existing is not None:
            return existing

        payload = receipt.as_dict()
        if self.hmac_key is not None:
            payload[HMAC_FIELD] = self._sign(payload)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".paypal-receipt-",
            suffix=".json",
            dir=str(self.root),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(
                    payload,
                    handle,
                    ensure_ascii=False,
                    sort_keys=True,
                    indent=2,
                )
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return payload

    def list_receipts(self) -> list[dict[str, Any]]:
        results = []
        for path in sorted(self.root.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            self._verify(payload)
            results.append(payload)
        return results


def persist_verified_webhook(
    store: PayPalReceiptStore,
    result: dict[str, Any],
) -> tuple[bool, bool]:
    if result.get("verified") is not True:
        return False, False
    event_id = str(result.get("event_id") or "").strip()
    if not event_id:
        raise ValueError("verified PayPal webhook has no event id")
    existing = store.get(event_id)
    receipt = PayPalReceipt(
        event_id=event_id,
        event_type=str(result.get("event_type") or ""),
        state=str(result.get("state") or "VERIFIED_IGNORED"),
        capture_id=result.get("capture_id"),
        order_id=result.get("order_id"),
        amount=result.get("amount"),
        currency=result.get("currency"),
        payee_email=result.get("payee_email"),
        merchant_id=result.get("merchant_id"),
        verified=True,
        raw_event=result.get("raw_event") or {},
    )
    store.save(receipt)
    return True, existing is not None
