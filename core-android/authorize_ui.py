#!/usr/bin/env python3
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
for path in (
    ROOT / "core-android" / "src",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
):
    sys.path.insert(0, str(path))

from android_tools import (
    ANDROID_OBSERVE_SCOPE,
    ANDROID_UI_SCOPE,
    ANDROID_UI_SERVICE,
)
from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from permissions import Authorization, RiskLevel


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Issue a short-lived signed CORE Android UI permit"
    )
    parser.add_argument("package")
    parser.add_argument(
        "--actor",
        default="CORE",
        choices=("CORE", "external:chatgpt"),
    )
    parser.add_argument("--minutes", type=int, default=15)
    args = parser.parse_args(argv[1:])

    if not re.fullmatch(r"[A-Za-z0-9._]+", args.package):
        parser.error("invalid Android package name")
    if not 1 <= args.minutes <= 60:
        parser.error("--minutes must be between 1 and 60")

    authority = AuthorizationAuthority.open_or_create(
        ROOT
        / "core-permissions"
        / "state"
        / "founder.authority.key"
    )
    store = SignedAuthorizationStore(
        ROOT
        / "core-permissions"
        / "data"
        / "authorizations.jsonl",
        authority=authority,
    )

    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(minutes=args.minutes)
    ).isoformat()

    grants = []
    for action, scope in (
        ("android.screen.observe", ANDROID_OBSERVE_SCOPE),
        ("android.ui.inspect", ANDROID_OBSERVE_SCOPE),
        ("android.ui.action", ANDROID_UI_SCOPE),
    ):
        authorization = Authorization(
            action=action,
            actor=args.actor,
            max_risk=RiskLevel.MODERATE_EXTERNAL,
            destination=args.package,
            service=ANDROID_UI_SERVICE,
            permission_scope=scope,
            granted_by="founder",
        )
        store.install(
            authority.issue(
                authorization,
                expires_at=expires_at,
            )
        )
        grants.append(authorization)

    print(
        json.dumps(
            {
                "status": "AUTHORIZED",
                "authorization_ids": [
                    authorization.id
                    for authorization in grants
                ],
                "actor": args.actor,
                "actions": [
                    authorization.action
                    for authorization in grants
                ],
                "package": args.package,
                "scopes": sorted(
                    {
                        authorization.permission_scope
                        for authorization in grants
                    }
                ),
                "expires_at": expires_at,
                "note": (
                    "Permit is package-scoped and expires automatically. "
                    "It does not authorize identity, payment, shell, or "
                    "other CORE capabilities."
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
