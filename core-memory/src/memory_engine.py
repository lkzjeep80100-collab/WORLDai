from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import json
import uuid


ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schema" / "memory-schema-v1.0.json"

with SCHEMA_PATH.open(encoding="utf-8") as f:
    SCHEMA = json.load(f)

MEMORY_DOMAINS = frozenset(SCHEMA["memory_domains"])
MEMORY_LAYERS = frozenset(SCHEMA["memory_layers"])

SOURCE_TYPES = frozenset({
    "founder",
    "core_observation",
    "tool",
    "system",
    "external",
})


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()

@dataclass(frozen=True)
class MemoryRecord:
    id: str
    domain: str
    layer: str
    title: str
    value: Any
    status: str
    confidence: float
    source_type: str
    created_at: str
    updated_at: str
    supersedes: str | None = None
    tags: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "domain": self.domain,
            "layer": self.layer,
            "title": self.title,
            "value": self.value,
            "status": self.status,
            "confidence": self.confidence,
            "source_type": self.source_type,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "supersedes": self.supersedes,
            "tags": list(self.tags),
        }

class MemoryValidationError(ValueError):
    pass


class IdentityProtectionError(PermissionError):
    pass


class MemoryEngine:
    """
    Storage-independent CORE memory logic.

    Persistence belongs to adapters, not to this class. Identity-critical
    writes require a verifier injected from CORE's authorization boundary.
    """

    def __init__(self, *, identity_authorizer=None) -> None:
        self._identity_authorizer = identity_authorizer

    def create_record(
        self,
        *,
        domain: str,
        layer: str,
        title: str,
        value: Any,
        source_type: str,
        confidence: float = 1.0,
        status: str = "current",
        supersedes: str | None = None,
        tags: list[str] | tuple[str, ...] | None = None,
        identity_authorization_id: str | None = None,
    ) -> MemoryRecord:

        if domain not in MEMORY_DOMAINS:
            raise MemoryValidationError(f"Unknown memory domain: {domain}")

        if layer not in MEMORY_LAYERS:
            raise MemoryValidationError(f"Unknown memory layer: {layer}")

        if source_type not in SOURCE_TYPES:
            raise MemoryValidationError(f"Unknown source type: {source_type}")

        if not 0.0 <= confidence <= 1.0:
            raise MemoryValidationError(
                "confidence must be between 0.0 and 1.0"
            )

        if not title.strip():
            raise MemoryValidationError("title cannot be empty")

        identity_critical = domain == "IDENTITY" or layer == "identity"
        if identity_critical:
            context = {
                "domain": domain,
                "layer": layer,
                "title": title.strip(),
                "source_type": source_type,
            }
            if self._identity_authorizer is None:
                raise IdentityProtectionError(
                    "Identity memory requires signed authorization proof"
                )
            try:
                authorized = bool(
                    self._identity_authorizer(
                        identity_authorization_id,
                        context,
                    )
                )
            except Exception as exc:
                raise IdentityProtectionError(
                    "Identity authorization verification failed"
                ) from exc
            if not authorized:
                raise IdentityProtectionError(
                    "Identity memory authorization was absent, invalid, expired, revoked, or out of scope"
                )

        now = utc_now()

        return MemoryRecord(
            id=str(uuid.uuid4()),
            domain=domain,
            layer=layer,
            title=title.strip(),
            value=value,
            status=status,
            confidence=float(confidence),
            source_type=source_type,
            created_at=now,
            updated_at=now,
            supersedes=supersedes,
            tags=tuple(tags or ()),
        )
