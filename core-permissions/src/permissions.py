from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
import uuid


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RiskLevel(int, Enum):
    OBSERVATION = 0
    REVERSIBLE = 1
    MODERATE_EXTERNAL = 2
    SENSITIVE = 3
    CRITICAL = 4


class PermissionDecision(str, Enum):
    ALLOW = "ALLOW"
    ASK = "ASK"
    DENY = "DENY"


@dataclass(frozen=True)
class ActionRequest:
    action: str
    risk: RiskLevel
    actor: str = "CORE"

    amount: str | None = None
    destination: str | None = None
    service: str | None = None
    permission_scope: str | None = None
    account: str | None = None
    irreversible: bool = False
    strategic_objective: str | None = None

    affected_systems: tuple[str, ...] = field(default_factory=tuple)
    metadata: dict[str, Any] = field(default_factory=dict)

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=utc_now)


@dataclass(frozen=True)
class Authorization:
    """
    Explicit authorization scope.

    Authorization is exact: unspecified material properties do not
    silently become authorized.
    """
    action: str
    actor: str = "CORE"

    max_risk: RiskLevel = RiskLevel.OBSERVATION

    amount: str | None = None
    destination: str | None = None
    service: str | None = None
    permission_scope: str | None = None
    account: str | None = None
    irreversible: bool = False
    strategic_objective: str | None = None
    max_uses: int | None = None

    granted_by: str = "founder"

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.max_uses is not None:
            if type(self.max_uses) is not int or self.max_uses < 1:
                raise ValueError("max_uses must be a positive integer or None")


@dataclass(frozen=True)
class PermissionResult:
    request_id: str
    decision: PermissionDecision
    reason: str
    permission_basis: str | None
    risk: RiskLevel
    evaluated_at: str = field(default_factory=utc_now)


MATERIAL_FIELDS = (
    "amount",
    "destination",
    "service",
    "permission_scope",
    "account",
    "strategic_objective",
)


CORE_FINANCIAL_SERVICE = "paypal"
CORE_FINANCIAL_ACCOUNT = "loveluna8069@gmail.com"
CORE_FINANCIAL_ACTION_PREFIX = "finance."


class DirectAuthorizationGrantDisabled(PermissionError):
    pass


class PermissionEngine:

    def __init__(self, authorization_store=None) -> None:
        self.authorization_store = authorization_store

    def grant(self, authorization: Authorization) -> str:
        raise DirectAuthorizationGrantDisabled(
            "Raw Authorization objects cannot be granted directly; "
            "install a signed authorization through the authorization store"
        )

    def revoke(self, authorization_id: str) -> bool:
        if self.authorization_store is None:
            return False
        return self.authorization_store.revoke(authorization_id)

    def consume_authorization(self, authorization_id: str) -> bool:
        if self.authorization_store is None:
            return False
        return self.authorization_store.consume(authorization_id)

    def get_authorization(
        self,
        authorization_id: str,
    ) -> Authorization | None:
        if self.authorization_store is None:
            return None
        entry = self.authorization_store.get(authorization_id)
        if entry is None or entry.revoked:
            return None
        return entry.signed.authorization

    def _authorizations(self) -> tuple[Authorization, ...]:
        if self.authorization_store is None:
            return ()
        return self.authorization_store.active_authorizations()

    def _covers(
        self,
        authorization: Authorization,
        request: ActionRequest,
    ) -> bool:

        if authorization.actor != request.actor:
            return False

        if authorization.action != request.action:
            return False

        if request.risk > authorization.max_risk:
            return False

        if request.irreversible and not authorization.irreversible:
            return False

        for field_name in MATERIAL_FIELDS:
            requested = getattr(request, field_name)
            authorized = getattr(authorization, field_name)

            # If the action introduces a material property,
            # the authorization must explicitly cover it.
            if requested is not None and requested != authorized:
                return False

        return True

    def evaluate(
        self,
        request: ActionRequest,
    ) -> PermissionResult:

        if request.action.startswith(CORE_FINANCIAL_ACTION_PREFIX):
            if (
                request.service != CORE_FINANCIAL_SERVICE
                or request.account != CORE_FINANCIAL_ACCOUNT
            ):
                return PermissionResult(
                    request_id=request.id,
                    decision=PermissionDecision.DENY,
                    reason=(
                        "Financial authority is hard-bound to PayPal account "
                        f"{CORE_FINANCIAL_ACCOUNT}"
                    ),
                    permission_basis=None,
                    risk=request.risk,
                )

        # Level 4 always requires human intervention.
        if request.risk == RiskLevel.CRITICAL:
            return PermissionResult(
                request_id=request.id,
                decision=PermissionDecision.ASK,
                reason="Critical or irreversible action requires human intervention",
                permission_basis=None,
                risk=request.risk,
            )

        # Levels 0 and 1 are autonomous by default when they
        # do not claim irreversible effects.
        if (
            request.risk in {
                RiskLevel.OBSERVATION,
                RiskLevel.REVERSIBLE,
            }
            and not request.irreversible
        ):
            return PermissionResult(
                request_id=request.id,
                decision=PermissionDecision.ALLOW,
                reason="Autonomous action within low-risk doctrine",
                permission_basis="canonical-low-risk-default",
                risk=request.risk,
            )

        # Level 2+ must be covered by existing authorization.
        for authorization in self._authorizations():
            if self._covers(authorization, request):
                return PermissionResult(
                    request_id=request.id,
                    decision=PermissionDecision.ALLOW,
                    reason="Existing authorization covers requested action",
                    permission_basis=authorization.id,
                    risk=request.risk,
                )

        return PermissionResult(
            request_id=request.id,
            decision=PermissionDecision.ASK,
            reason="No existing authorization covers the requested scope",
            permission_basis=None,
            risk=request.risk,
        )
