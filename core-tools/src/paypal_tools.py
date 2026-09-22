from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import base64
import json
import os
import re

from permissions import RiskLevel
try:
    from permissions import SensitiveDomain
except ImportError:
    SensitiveDomain = None
from registry import ToolDefinition, ToolRegistry
from verification import VerificationResult


PAYPAL_SERVICE = "paypal"
PAYPAL_ACCOUNT = "loveluna8069@gmail.com"
PAYPAL_LIVE_BASE = "https://api-m.paypal.com"
PAYPAL_SANDBOX_BASE = "https://api-m.sandbox.paypal.com"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
REFERENCE_RE = re.compile(r"^[A-Za-z0-9._:-]{1,63}$")
PAYMENT_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,108}$")
PAYMENT_RESOURCE_ID_RE = re.compile(r"^[A-Z]{3}-[A-Z0-9]+$")


class PayPalBackendUnavailable(RuntimeError):
    pass


def _normalize_amount(value: Any) -> str:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("amount must be a decimal number") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError("amount must be greater than zero")
    if amount.as_tuple().exponent < -2:
        raise ValueError("EUR payouts support at most two decimals")
    return f"{amount.quantize(Decimal('0.01')):.2f}"


def _validate_payout_args(args: dict[str, Any]) -> dict[str, str]:
    allowed = {"amount", "currency", "destination", "reference", "note"}
    unknown = set(args) - allowed
    if unknown:
        raise ValueError(f"unsupported PayPal payout fields: {sorted(unknown)}")
    required = {"amount", "currency", "destination", "reference"}
    missing = required - set(args)
    if missing:
        raise ValueError(f"missing PayPal payout fields: {sorted(missing)}")
    currency = str(args["currency"]).strip().upper()
    if currency != "EUR":
        raise ValueError("CORE PayPal payouts are currently restricted to EUR")
    destination = str(args["destination"]).strip()
    if not EMAIL_RE.fullmatch(destination):
        raise ValueError("destination must be a valid recipient email")
    reference = str(args["reference"]).strip()
    if not REFERENCE_RE.fullmatch(reference):
        raise ValueError("reference must be 1-63 safe identifier characters")
    note = str(args.get("note") or "").strip()
    if len(note) > 500:
        raise ValueError("note must be <= 500 characters")
    return {
        "amount": _normalize_amount(args["amount"]),
        "currency": currency,
        "destination": destination,
        "reference": reference,
        "note": note,
    }


def _validate_payment_link_args(args: dict[str, Any]) -> dict[str, str]:
    allowed = {"amount", "currency", "name", "description", "reference"}
    unknown = set(args) - allowed
    if unknown:
        raise ValueError(
            f"unsupported PayPal payment-link fields: {sorted(unknown)}"
        )
    required = {"amount", "currency", "name", "reference"}
    missing = required - set(args)
    if missing:
        raise ValueError(
            f"missing PayPal payment-link fields: {sorted(missing)}"
        )
    currency = str(args["currency"]).strip().upper()
    if currency != "EUR":
        raise ValueError(
            "CORE PayPal payment links are currently restricted to EUR"
        )
    name = str(args["name"]).strip()
    if not name or len(name) > 127:
        raise ValueError("name must be between 1 and 127 characters")
    description = str(args.get("description") or "").strip()
    if len(description) > 2048:
        raise ValueError("description must be <= 2048 characters")
    reference = str(args["reference"]).strip()
    if not PAYMENT_REQUEST_ID_RE.fullmatch(reference):
        raise ValueError(
            "reference must be 1-108 letters, digits, _ or -"
        )
    return {
        "amount": _normalize_amount(args["amount"]),
        "currency": currency,
        "name": name,
        "description": description,
        "reference": reference,
    }


class PayPalPayoutClient:
    def __init__(self) -> None:
        self.mode = str(os.environ.get("CORE_PAYPAL_MODE", "sandbox")).strip().lower()
        if self.mode not in {"sandbox", "live"}:
            self.mode = "invalid"
        self.client_id = os.environ.get("CORE_PAYPAL_CLIENT_ID")
        self.client_secret = os.environ.get("CORE_PAYPAL_CLIENT_SECRET")
    @property
    def base_url(self) -> str | None:
        if self.mode == "live":
            return PAYPAL_LIVE_BASE
        if self.mode == "sandbox":
            return PAYPAL_SANDBOX_BASE
        return None

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.client_id and self.client_secret)

    def status(self) -> dict[str, Any]:
        return {
            "command": "paypal-status",
            "service": PAYPAL_SERVICE,
            "account": PAYPAL_ACCOUNT,
            "mode": self.mode,
            "configured": self.configured,
            "credentials_source": "environment" if self.configured else None,
        }

    @staticmethod
    def _error_detail(exc: HTTPError) -> str:
        try:
            raw = exc.read().decode("utf-8", "replace")
            data = json.loads(raw)
        except Exception:
            return f"HTTP {exc.code}"
        name = data.get("name") or data.get("error") or "paypal_error"
        message = data.get("message") or data.get("error_description") or ""
        return f"HTTP {exc.code} {name}: {message}".strip()
    def _token(self) -> str:
        if not self.configured:
            raise PayPalBackendUnavailable(
                "PayPal backend is not configured; client credentials are absent"
            )
        pair = f"{self.client_id}:{self.client_secret}".encode("utf-8")
        basic = base64.b64encode(pair).decode("ascii")
        request = Request(
            f"{self.base_url}/v1/oauth2/token",
            data=b"grant_type=client_credentials",
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise PayPalBackendUnavailable(self._error_detail(exc)) from exc
        except (URLError, TimeoutError) as exc:
            raise PayPalBackendUnavailable(f"PayPal OAuth unavailable: {exc}") from exc
        token = payload.get("access_token")
        if not isinstance(token, str) or not token:
            raise PayPalBackendUnavailable("PayPal OAuth returned no access token")
        return token
    def create_payment_link(
        self,
        args: dict[str, Any],
    ) -> dict[str, Any]:
        item = _validate_payment_link_args(args)
        token = self._token()
        line_item = {
            "name": item["name"],
            "product_id": item["reference"],
            "unit_amount": {
                "currency_code": item["currency"],
                "value": item["amount"],
            },
            "collect_shipping_address": False,
        }
        if item["description"]:
            line_item["description"] = item["description"]
        payload = {
            "integration_mode": "LINK",
            "type": "BUY_NOW",
            "reusable": "MULTIPLE",
            "line_items": [line_item],
        }
        request = Request(
            f"{self.base_url}/v1/checkout/payment-resources",
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "PayPal-Request-Id": item["reference"],
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(self._error_detail(exc)) from exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError(
                f"PayPal payment-link creation unavailable: {exc}"
            ) from exc

        resource_id = result.get("id")
        payment_link = result.get("payment_link")
        status = result.get("status")
        return {
            "command": "paypal-payment-link-create",
            "service": PAYPAL_SERVICE,
            "account": PAYPAL_ACCOUNT,
            "mode": self.mode,
            "resource_id": resource_id,
            "payment_link": payment_link,
            "status": status,
            "amount": f"{item['amount']} {item['currency']}",
            "name": item["name"],
            "reference": item["reference"],
            "active": bool(resource_id)
            and isinstance(payment_link, str)
            and status == "ACTIVE",
        }

    def get_payment_link(
        self,
        resource_id: str,
    ) -> dict[str, Any]:
        resource_id = str(resource_id).strip().upper()
        if not PAYMENT_RESOURCE_ID_RE.fullmatch(resource_id):
            raise ValueError("invalid PayPal payment resource id")
        token = self._token()
        request = Request(
            f"{self.base_url}/v1/checkout/payment-resources/{resource_id}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            method="GET",
        )
        try:
            with urlopen(request, timeout=20) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(self._error_detail(exc)) from exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError(
                f"PayPal payment-link lookup unavailable: {exc}"
            ) from exc

        return {
            "command": "paypal-payment-link-get",
            "service": PAYPAL_SERVICE,
            "account": PAYPAL_ACCOUNT,
            "mode": self.mode,
            "resource_id": result.get("id"),
            "payment_link": result.get("payment_link"),
            "status": result.get("status"),
            "integration_mode": result.get("integration_mode"),
            "type": result.get("type"),
            "reusable": result.get("reusable"),
            "active": result.get("status") == "ACTIVE",
        }

    def create_payout(self, args: dict[str, Any]) -> dict[str, Any]:
        item = _validate_payout_args(args)
        token = self._token()
        payload = {
            "sender_batch_header": {
                "sender_batch_id": item["reference"],
                "recipient_type": "EMAIL",
                "email_subject": "WORLDai CORE PayPal payout",
                "email_message": "Payment sent through authorized CORE workflow.",
            },
            "items": [{
                "recipient_type": "EMAIL",
                "amount": {
                    "value": item["amount"],
                    "currency": item["currency"],
                },
                "receiver": item["destination"],
                "note": item["note"],
                "sender_item_id": item["reference"],
            }],
        }
        request = Request(
            f"{self.base_url}/v1/payments/payouts",
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "PayPal-Request-Id": item["reference"],
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(self._error_detail(exc)) from exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError(f"PayPal payout unavailable: {exc}") from exc

        header = result.get("batch_header") or {}
        batch_id = header.get("payout_batch_id")
        batch_status = header.get("batch_status")
        return {
            "command": "paypal-payout",
            "service": PAYPAL_SERVICE,
            "account": PAYPAL_ACCOUNT,
            "mode": self.mode,
            "amount": f"{item['amount']} {item['currency']}",
            "destination": item["destination"],
            "reference": item["reference"],
            "payout_batch_id": batch_id,
            "batch_status": batch_status,
            "accepted": bool(batch_id) and batch_status in {
                "PENDING", "PROCESSING", "SUCCESS"
            },
        }


def register_paypal_tools(
    registry: ToolRegistry,
    client: PayPalPayoutClient | None = None,
) -> None:
    client = client or PayPalPayoutClient()
    def status_handler(args: dict[str, Any]) -> dict[str, Any]:
        if args:
            raise ValueError("finance.paypal.status does not accept arguments")
        return client.status()

    def status_verifier(args, result) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and result.get("command") == "paypal-status"
            and result.get("service") == PAYPAL_SERVICE
            and result.get("account") == PAYPAL_ACCOUNT
            and isinstance(result.get("configured"), bool)
        )
        return VerificationResult(ok, "PayPal backend status verified" if ok else "PayPal status invalid")

    registry.register(ToolDefinition(
        name="finance.paypal.status",
        description="Inspect CORE PayPal backend configuration without exposing credentials.",
        risk=RiskLevel.OBSERVATION,
        affected_systems=("PayPal", "CORE finance"),
        handler=status_handler,
        verifier=status_verifier,
        permission_context=lambda args: {
            "service": PAYPAL_SERVICE,
            "account": PAYPAL_ACCOUNT,
            "permission_scope": "paypal-status",
        },
    ))

    def create_link_handler(args: dict[str, Any]) -> dict[str, Any]:
        return client.create_payment_link(args)

    def create_link_context(args: dict[str, Any]) -> dict[str, Any]:
        item = _validate_payment_link_args(args)
        return {
            "amount": f"{item['amount']} {item['currency']}",
            "destination": PAYPAL_ACCOUNT,
            "service": PAYPAL_SERVICE,
            "account": PAYPAL_ACCOUNT,
            "permission_scope": f"paypal-{client.mode}-receive-link-create",
            "strategic_objective": "authorized-paypal-receive-payment",
        }

    def create_link_verifier(args, result) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and result.get("command") == "paypal-payment-link-create"
            and result.get("service") == PAYPAL_SERVICE
            and result.get("account") == PAYPAL_ACCOUNT
            and result.get("active") is True
            and isinstance(result.get("resource_id"), str)
            and bool(result.get("resource_id"))
            and isinstance(result.get("payment_link"), str)
            and result.get("payment_link", "").startswith("https://")
        )
        return VerificationResult(
            ok,
            (
                "PayPal active payment link created and verified"
                if ok
                else "PayPal payment link creation not verified"
            ),
        )

    registry.register(ToolDefinition(
        name="finance.paypal.receive.link.create",
        description=(
            "Create a fixed-price reusable PayPal-hosted payment link "
            "for the hard-bound CORE PayPal account."
        ),
        risk=RiskLevel.MODERATE_EXTERNAL,
        affected_systems=("PayPal", "incoming payments"),
        handler=create_link_handler,
        verifier=create_link_verifier,
        permission_context=create_link_context,
    ))

    def get_link_handler(args: dict[str, Any]) -> dict[str, Any]:
        if set(args) != {"resource_id"}:
            raise ValueError(
                "finance.paypal.receive.link.get requires only resource_id"
            )
        return client.get_payment_link(args["resource_id"])

    def get_link_verifier(args, result) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and result.get("command") == "paypal-payment-link-get"
            and result.get("service") == PAYPAL_SERVICE
            and result.get("account") == PAYPAL_ACCOUNT
            and result.get("resource_id")
            == str(args["resource_id"]).strip().upper()
        )
        return VerificationResult(
            ok,
            (
                "PayPal payment-link resource read verified"
                if ok
                else "PayPal payment-link read invalid"
            ),
        )

    registry.register(ToolDefinition(
        name="finance.paypal.receive.link.get",
        description=(
            "Read one PayPal payment-link resource. This reports link "
            "state, not proof that a customer payment was received."
        ),
        risk=RiskLevel.OBSERVATION,
        affected_systems=("PayPal", "incoming payments"),
        handler=get_link_handler,
        verifier=get_link_verifier,
        permission_context=lambda args: {
            "service": PAYPAL_SERVICE,
            "account": PAYPAL_ACCOUNT,
            "permission_scope": "paypal-receive-link-read",
        },
    ))

    def payout_context(args: dict[str, Any]) -> dict[str, Any]:
        item = _validate_payout_args(args)
        mode = client.mode
        return {
            "amount": f"{item['amount']} {item['currency']}",
            "destination": item["destination"],
            "service": PAYPAL_SERVICE,
            "account": PAYPAL_ACCOUNT,
            "permission_scope": f"paypal-{mode}-payout",
            "irreversible": True,
            "strategic_objective": "authorized-paypal-financial-operation",
        }
    def payout_verifier(args, result) -> VerificationResult:
        ok = (
            isinstance(result, dict)
            and result.get("command") == "paypal-payout"
            and result.get("service") == PAYPAL_SERVICE
            and result.get("account") == PAYPAL_ACCOUNT
            and result.get("accepted") is True
            and isinstance(result.get("payout_batch_id"), str)
            and bool(result.get("payout_batch_id"))
        )
        detail = (
            "PayPal accepted payout batch and returned a batch id"
            if ok else "PayPal payout was not accepted"
        )
        return VerificationResult(ok, detail)

    kwargs = {}
    if SensitiveDomain is not None:
        kwargs["sensitive_domains"] = (SensitiveDomain.MONEY_MOVEMENT,)

    registry.register(ToolDefinition(
        name="finance.paypal.payout",
        description=(
            "Send one exact PayPal payout from the hard-bound CORE PayPal account. "
            "Requires a one-shot signed irreversible authorization."
        ),
        risk=RiskLevel.SENSITIVE,
        affected_systems=("PayPal", "money movement"),
        handler=client.create_payout,
        verifier=payout_verifier,
        permission_context=payout_context,
        **kwargs,
    ))
