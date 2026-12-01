from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
for path in (ROOT / "core-tools" / "src",):
    sys.path.insert(0, str(path))

import json

import paypal_receipts
from paypal_receipts import (
    HMAC_FIELD,
    PayPalReceipt,
    PayPalReceiptStore,
    persist_verified_webhook,
)


def make_receipt(event_id: str = "WH-TEST-1") -> PayPalReceipt:
    return PayPalReceipt(
        event_id=event_id,
        event_type="PAYMENT.CAPTURE.COMPLETED",
        state="PAID",
        capture_id="8XA123456B",
        order_id=None,
        amount="25.00",
        currency="EUR",
        payee_email="founder@example.com",
        merchant_id="MERCHANT-1",
        verified=True,
        raw_event={"id": event_id},
    )


def test_receipt_is_signed_and_verifies_with_key():
    with tempfile.TemporaryDirectory() as tmp:
        store = PayPalReceiptStore(Path(tmp), hmac_key="test-key")
        saved = store.save(make_receipt())
        assert saved[HMAC_FIELD]

        loaded = store.get("WH-TEST-1")
        assert loaded is not None
        assert loaded["state"] == "PAID"
        assert loaded[HMAC_FIELD] == saved[HMAC_FIELD]
        assert store.list_receipts()[0]["event_id"] == "WH-TEST-1"


def test_tampered_receipt_is_refused():
    with tempfile.TemporaryDirectory() as tmp:
        store = PayPalReceiptStore(Path(tmp), hmac_key="test-key")
        store.save(make_receipt())

        path = store._path("WH-TEST-1")
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["amount"] = "999.00"
        path.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2),
            encoding="utf-8",
        )

        try:
            store.get("WH-TEST-1")
        except ValueError as error:
            assert "HMAC" in str(error)
        else:
            raise AssertionError("tampered receipt was served")
        try:
            store.list_receipts()
        except ValueError as error:
            assert "HMAC" in str(error)
        else:
            raise AssertionError("tampered receipt listed")


def test_unsigned_receipt_is_refused_when_key_configured():
    with tempfile.TemporaryDirectory() as tmp:
        unsigned_store = PayPalReceiptStore(Path(tmp), hmac_key="")
        unsigned_store.save(make_receipt())

        enforcing_store = PayPalReceiptStore(Path(tmp), hmac_key="test-key")
        try:
            enforcing_store.get("WH-TEST-1")
        except ValueError as error:
            assert "HMAC" in str(error)
        else:
            raise AssertionError("unsigned receipt was served")


def test_legacy_store_without_key_keeps_reading_unsigned():
    with tempfile.TemporaryDirectory() as tmp:
        unsigned_store = PayPalReceiptStore(Path(tmp), hmac_key="")
        unsigned_store.save(make_receipt())

        legacy_store = PayPalReceiptStore(Path(tmp), hmac_key="")
        loaded = legacy_store.get("WH-TEST-1")
        assert loaded is not None
        assert loaded["amount"] == "25.00"


def test_key_comes_from_env_when_not_given(monkeypatch=None):
    import os

    old = os.environ.pop(paypal_receipts.HMAC_KEY_ENV, None)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            os.environ[paypal_receipts.HMAC_KEY_ENV] = "env-key"
            store = PayPalReceiptStore(Path(tmp))
            assert store.hmac_key == "env-key"
            store.save(make_receipt("WH-ENV-1"))
            assert store.get("WH-ENV-1") is not None

        with tempfile.TemporaryDirectory() as tmp:
            os.environ.pop(paypal_receipts.HMAC_KEY_ENV, None)
            store = PayPalReceiptStore(Path(tmp))
            assert store.hmac_key is None
            store.save(make_receipt("WH-ENV-2"))
            assert HMAC_FIELD not in store.get("WH-ENV-2")
    finally:
        if old is None:
            os.environ.pop(paypal_receipts.HMAC_KEY_ENV, None)
        else:
            os.environ[paypal_receipts.HMAC_KEY_ENV] = old


def test_persist_verified_webhook_signs_when_key_configured():
    with tempfile.TemporaryDirectory() as tmp:
        store = PayPalReceiptStore(Path(tmp), hmac_key="test-key")
        saved, duplicate = persist_verified_webhook(
            store,
            {
                "verified": True,
                "event_id": "WH-SIGN-1",
                "event_type": "PAYMENT.CAPTURE.COMPLETED",
                "state": "PAID",
                "amount": "19.00",
                "currency": "EUR",
                "payee_email": "founder@example.com",
                "raw_event": {},
            },
        )
        assert saved is True
        assert duplicate is False
        assert store.get("WH-SIGN-1") is not None


print("test_paypal_receipts_hmac: ALL PASSED")
