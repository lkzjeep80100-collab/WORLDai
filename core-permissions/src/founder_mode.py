from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import json
import re

from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from permissions import Authorization, RiskLevel


MODE_FILE = "founder-l2.json"
OBJECTIVE = "founder-standing-android-l2"
ALLOWLIST_FILE = "founder-android-allowlist.json"
PACKAGE_RE = re.compile(r"^[A-Za-z0-9_.]{1,160}$")
GRANT_HOURS = 24

TOOL_SCOPE = {
    "android.screen.observe": ("android-ui", "observe"),
    "android.ui.inspect": ("android-ui", "observe"),
    "android.ui.action": ("android-ui", "interactive"),
}
SENSITIVE_TERMS = (
    "bank",
    "revolut",
    "paypal",
    "authenticator",
    "password",
    "bitwarden",
    "1password",
    "wallet",
    "crypto",
    "binance",
    "coinbase",
    "metamask",
    "ledger",
    "finance",
    "stripe",
)


def _state_path(root: Path) -> Path:
    return root / "core-permissions" / "state" / MODE_FILE


def mode_enabled(root: str | Path) -> bool:
    root = Path(root)
    path = _state_path(root)
    if not path.is_file():
        return False
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return (
        isinstance(raw, dict)
        and raw.get("enabled") is True
        and raw.get("max_risk") == int(RiskLevel.MODERATE_EXTERNAL)
    )
def package_requires_manual_confirmation(package: str) -> bool:
    normalized = package.lower()
    return any(term in normalized for term in SENSITIVE_TERMS)


def _allowlist_path(root: Path) -> Path:
    return root / "core-permissions" / "state" / ALLOWLIST_FILE


def allowed_android_packages(root: str | Path) -> frozenset[str]:
    root = Path(root)
    path = _allowlist_path(root)
    if not path.is_file():
        return frozenset()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return frozenset()
    if not isinstance(raw, list):
        return frozenset()
    return frozenset(
        item for item in raw
        if isinstance(item, str) and PACKAGE_RE.fullmatch(item)
    )


def set_allowed_android_packages(
    root: str | Path,
    packages: list[str],
) -> frozenset[str]:
    root = Path(root)
    cleaned = sorted({
        item.strip()
        for item in packages
        if isinstance(item, str) and PACKAGE_RE.fullmatch(item.strip())
    })
    path = _allowlist_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(cleaned, indent=2) + "\n",
        encoding="utf-8",
    )
    return frozenset(cleaned)


def install_exact_android_grant(
    root: str | Path,
    *,
    actor: str,
    tool: str,
    package: str,
) -> str | None:
    root = Path(root)
    if not mode_enabled(root):
        return None
    if tool not in TOOL_SCOPE:
        return None
    if not isinstance(package, str) or not PACKAGE_RE.fullmatch(package):
        return None
    if package not in allowed_android_packages(root):
        return None
    if package_requires_manual_confirmation(package):
        return None

    service, permission_scope = TOOL_SCOPE[tool]
    authority = AuthorizationAuthority.open_or_create(
        root / "core-permissions" / "state" / "founder.authority.key"
    )
    store = SignedAuthorizationStore(
        root / "core-permissions" / "data" / "authorizations.jsonl",
        authority=authority,
    )
    for current in store.active_authorizations():
        if (
            current.action == tool
            and current.actor == actor
            and current.max_risk == RiskLevel.MODERATE_EXTERNAL
            and current.destination == package
            and current.service == service
            and current.permission_scope == permission_scope
            and current.strategic_objective == OBJECTIVE
        ):
            return current.id

    authorization = Authorization(
        action=tool,
        actor=actor,
        max_risk=RiskLevel.MODERATE_EXTERNAL,
        destination=package,
        service=service,
        permission_scope=permission_scope,
        strategic_objective=OBJECTIVE,
        granted_by="founder",
    )
    expires_at = (
        datetime.now(timezone.utc) + timedelta(hours=GRANT_HOURS)
    ).isoformat()
    return store.install(
        authority.issue(authorization, expires_at=expires_at)
    )


def revoke_founder_grants(root: str | Path) -> int:
    root = Path(root)
    store = SignedAuthorizationStore(
        root / "core-permissions" / "data" / "authorizations.jsonl",
        authority=AuthorizationAuthority.open_or_create(
            root / "core-permissions" / "state" / "founder.authority.key"
        ),
    )
    revoked = 0
    for current in store.active_authorizations():
        if current.strategic_objective == OBJECTIVE:
            if store.revoke(current.id):
                revoked += 1
    return revoked


def disable_founder_mode(root: str | Path) -> int:
    root = Path(root)
    path = _state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {"enabled": False, "max_risk": int(RiskLevel.MODERATE_EXTERNAL)},
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    return revoke_founder_grants(root)


def founder_mode_status(root: str | Path) -> dict[str, Any]:
    root = Path(root)
    return {
        "enabled": mode_enabled(root),
        "max_risk": int(RiskLevel.MODERATE_EXTERNAL),
        "objective": OBJECTIVE,
        "grant_hours": GRANT_HOURS,
        "allowed_packages": sorted(allowed_android_packages(root)),
        "sensitive_packages_require_manual_confirmation": True,
    }
