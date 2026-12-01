from pathlib import Path
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-tools" / "src",
):
    sys.path.insert(0, str(path))

import paypal_tools
from paypal_tools import PayPalPayoutClient


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps({
            "batch_header": {
                "payout_batch_id": "TEST-CAP-BATCH-1",
                "batch_status": "PENDING",
            }
        }).encode("utf-8")


def payout_args(amount):
    return {
        "amount": amount,
        "currency": "EUR",
        "destination": "founder@example.com",
        "reference": "cap-test",
    }


import tempfile

with tempfile.TemporaryDirectory() as tmpdir:
    client = PayPalPayoutClient()
    client.mode = "sandbox"
    client._token = lambda: "test-token"

    os.environ["CORE_PAYPAL_MAX_PAYOUT"] = "5.00"
    try:
        try:
            client.create_payout(payout_args("10.00"))
            raise AssertionError("payout above cap must be rejected")
        except ValueError as exc:
            assert "exceeds founder cap" in str(exc), str(exc)
    finally:
        del os.environ["CORE_PAYPAL_MAX_PAYOUT"]

    original_urlopen = paypal_tools.urlopen
    paypal_tools.urlopen = lambda request, timeout=None: FakeResponse()
    try:
        os.environ["CORE_PAYPAL_MAX_PAYOUT"] = "50.00"
        try:
            result = client.create_payout(payout_args("10.00"))
            assert result["accepted"] is True, result
            assert result["payout_batch_id"] == "TEST-CAP-BATCH-1"
        finally:
            del os.environ["CORE_PAYPAL_MAX_PAYOUT"]

        os.environ["CORE_PAYPAL_MAX_PAYOUT"] = "10.00"
        try:
            result = client.create_payout(payout_args("10.00"))
            assert result["accepted"] is True, result
        finally:
            del os.environ["CORE_PAYPAL_MAX_PAYOUT"]

        os.environ["CORE_PAYPAL_MAX_PAYOUT"] = "not-a-number"
        try:
            try:
                client.create_payout(payout_args("1.00"))
                raise AssertionError("invalid cap must be rejected")
            except ValueError as exc:
                assert "CORE_PAYPAL_MAX_PAYOUT" in str(exc), str(exc)
        finally:
            del os.environ["CORE_PAYPAL_MAX_PAYOUT"]

        os.environ["CORE_PAYPAL_MAX_PAYOUT"] = "-3"
        try:
            try:
                client.create_payout(payout_args("1.00"))
                raise AssertionError("negative cap must be rejected")
            except ValueError as exc:
                assert "greater than zero" in str(exc), str(exc)
        finally:
            del os.environ["CORE_PAYPAL_MAX_PAYOUT"]

        try:
            client.create_payout(payout_args("10.00"))
            raise AssertionError("payout without cap must be rejected")
        except ValueError as exc:
            assert "CORE_PAYPAL_MAX_PAYOUT must be configured" in str(exc), str(exc)
    finally:
        paypal_tools.urlopen = original_urlopen

print("CORE PAYPAL PAYOUT CAP: ALL TESTS PASSED")
