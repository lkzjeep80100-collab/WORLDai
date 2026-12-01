"""Founder approval helper for the CORE ACP adapter.

Mirrors the guard rails of the persistent task runtime's APPROVE_ONCE
transport (core-orchestrator/src/task_runtime.py):

- one-time, short-expiry signed authorizations only;
- risk levels 2 and 3 only (levels 0-1 rely on the low-risk default,
  level 4 never routes through an external transport);
- irreversible actions are always refused;
- material permission fields are derived by the registered tool definition
  and restricted to the same allow-list;
- the grant is installed through the signed authorization store, so the
  permission engine keeps enforcing non-expanding scope at execution time.

This replicates the documented founder-chat-approval trust prototype:
the signing key is local, so a menu click is treated as a founder approval
exactly like the chat transport already does. It is opt-in.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from authority import Authorization
from permissions import RiskLevel

APPROVAL_MINUTES = 15
ALLOWED_CONTEXT_FIELDS = {
    "amount",
    "destination",
    "service",
    "permission_scope",
    "account",
    "irreversible",
    "strategic_objective",
}
ELIGIBLE_RISKS = {RiskLevel.MODERATE_EXTERNAL, RiskLevel.SENSITIVE}


class FounderApproval:
    """Signs one-time founder grants for permission requests arriving via ACP."""

    def __init__(self, components: Any, *, minutes: int = APPROVAL_MINUTES) -> None:
        self.registry = components.registry
        self.permissions = components.permissions
        self.minutes = minutes

    def approve_once(
        self,
        tool: str,
        arguments: dict[str, Any],
        *,
        actor: str,
    ) -> str:
        definition = self.registry.get(tool)
        if definition.risk not in ELIGIBLE_RISKS:
            raise PermissionError(
                "one-time approval only applies to risk levels 2 and 3"
            )

        permission_context = definition.permission_context(dict(arguments))
        unknown = set(permission_context) - ALLOWED_CONTEXT_FIELDS
        if unknown:
            raise ValueError(
                f"unsupported permission fields: {sorted(unknown)}"
            )
        if bool(permission_context.get("irreversible")):
            raise PermissionError(
                "irreversible actions require separate human intervention"
            )

        authorization_store = self.permissions.authorization_store
        if authorization_store is None:
            raise RuntimeError("signed authorization store is unavailable")

        authorization = Authorization(
            action=definition.name,
            actor=actor,
            max_risk=definition.risk,
            max_uses=1,
            amount=permission_context.get("amount"),
            destination=permission_context.get("destination"),
            service=permission_context.get("service"),
            permission_scope=permission_context.get("permission_scope"),
            account=permission_context.get("account"),
            irreversible=False,
            strategic_objective=permission_context.get("strategic_objective"),
            granted_by="founder-acp-approval",
        )
        expires_at = (
            datetime.now(timezone.utc) + timedelta(minutes=self.minutes)
        ).isoformat()
        return authorization_store.install(
            authorization_store.authority.issue(
                authorization,
                expires_at=expires_at,
            )
        )
