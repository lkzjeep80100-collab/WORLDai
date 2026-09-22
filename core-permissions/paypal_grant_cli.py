#!/usr/bin/env python3
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
import argparse
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core-permissions" / "src"))

from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from permissions import Authorization, RiskLevel


PAYPAL_ACCOUNT = "loveluna8069@gmail.com"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_amount(value: str) -> str:
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("amount must be a decimal number") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError("amount must be greater than zero")
    if amount.as_tuple().exponent < -2:
        raise ValueError("amount supports at most two decimals")
    return f"{amount.quantize(Decimal('0.01')):.2f} EUR"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Create one exact one-shot CORE PayPal payout or receive-link grant"
        )
    )
    parser.add_argument(
        "--operation",
        choices=("payout", "receive-link"),
        default="payout",
    )
    parser.add_argument("--amount", required=True)
    parser.add_argument("--destination")
    parser.add_argument(
        "--mode",
        choices=("sandbox", "live"),
        required=True,
    )
    parser.add_argument(
        "--duration-minutes",
        type=int,
        default=10,
    )
    args = parser.parse_args(argv[1:])

    if not 1 <= args.duration_minutes <= 15:
        parser.error("duration-minutes must be between 1 and 15")
    if args.operation == "payout":
        if not args.destination:
            parser.error("--destination is required for payout")
        destination = args.destination.strip()
        if not EMAIL_RE.fullmatch(destination):
            parser.error("destination must be a valid email")
    else:
        destination = PAYPAL_ACCOUNT

    try:
        amount = normalize_amount(args.amount)
    except ValueError as exc:
        parser.error(str(exc))

    authority = AuthorizationAuthority.open_or_create(
        ROOT / "core-permissions" / "state" / "founder.authority.key"
    )
    store = SignedAuthorizationStore(
        ROOT / "core-permissions" / "data" / "authorizations.jsonl",
        authority=authority,
    )
    if args.operation == "payout":
        action = "finance.paypal.payout"
        max_risk = RiskLevel.SENSITIVE
        permission_scope = f"paypal-{args.mode}-payout"
        irreversible = True
        objective = "authorized-paypal-financial-operation"
    else:
        action = "finance.paypal.receive.link.create"
        max_risk = RiskLevel.MODERATE_EXTERNAL
        permission_scope = f"paypal-{args.mode}-receive-link-create"
        irreversible = False
        objective = "authorized-paypal-receive-payment"

    authorization = Authorization(
        action=action,
        actor="CORE",
        max_risk=max_risk,
        amount=amount,
        destination=destination,
        service="paypal",
        permission_scope=permission_scope,
        account=PAYPAL_ACCOUNT,
        irreversible=irreversible,
        strategic_objective=objective,
        max_uses=1,
        granted_by="founder-explicit-paypal-one-shot",
    )
    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(minutes=args.duration_minutes)
    ).isoformat()
    authorization_id = store.install(
        authority.issue(
            authorization,
            expires_at=expires_at,
        )
    )
    print(json.dumps({
        "authorization_id": authorization_id,
        "action": authorization.action,
        "amount": authorization.amount,
        "destination": authorization.destination,
        "service": authorization.service,
        "account": authorization.account,
        "permission_scope": authorization.permission_scope,
        "irreversible": authorization.irreversible,
        "max_uses": authorization.max_uses,
        "expires_at": expires_at,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
