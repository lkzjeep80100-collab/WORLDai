from __future__ import annotations

from typing import Any

from permissions import PermissionEngine, RiskLevel


IDENTITY_WRITE_ACTION = "memory.identity.write"
IDENTITY_WRITE_SCOPE = "core-memory:identity"
IDENTITY_WRITE_ACTOR = "CORE"


class IdentityMemoryAuthorizer:
    """
    Adapter between CORE Memory and the signed authorization boundary.

    Memory only receives an opaque authorization id. This adapter resolves it
    through the signed persistent store and accepts it only while the grant is
    active and exactly scoped for identity-memory writes.
    """

    def __init__(self, permission_engine: PermissionEngine) -> None:
        self.permission_engine = permission_engine

    def __call__(
        self,
        authorization_id: str | None,
        context: dict[str, Any],
    ) -> bool:
        if not isinstance(authorization_id, str) or not authorization_id:
            return False

        store = self.permission_engine.authorization_store
        if store is None:
            return False

        for authorization in store.active_authorizations():
            if authorization.id != authorization_id:
                continue
            return (
                authorization.action == IDENTITY_WRITE_ACTION
                and authorization.actor == IDENTITY_WRITE_ACTOR
                and authorization.max_risk >= RiskLevel.SENSITIVE
                and authorization.permission_scope == IDENTITY_WRITE_SCOPE
                and authorization.granted_by == "founder"
            )

        return False
