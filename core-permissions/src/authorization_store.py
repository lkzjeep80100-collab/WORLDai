from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import json

from authority import AuthorizationAuthority, SignedAuthorization
from permissions import Authorization


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class AuthorizationStoreError(RuntimeError):
    pass


class AuthorizationTamperError(AuthorizationStoreError):
    pass


@dataclass(frozen=True)
class StoredAuthorization:
    signed: SignedAuthorization
    revoked: bool = False
    revoked_at: str | None = None
    use_count: int = 0


class SignedAuthorizationStore:
    """
    Persistent store for signed authorization grants.

    Each grant is cryptographically authenticated before it is accepted.
    Revocation is persisted locally. This is not rollback-proof against a
    fully compromised device; the Android runtime should later anchor trust
    in hardware-backed Keystore state.
    """

    def __init__(self, path: str | Path, *, authority: AuthorizationAuthority) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.authority = authority
        self._entries: dict[str, StoredAuthorization] = {}
        self._load()

    def _load(self) -> None:
        self._entries = {}
        if not self.path.exists():
            return

        with self.path.open(encoding="utf-8") as f:
            for line_no, line in enumerate(f, start=1):
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise AuthorizationTamperError(
                        f"invalid authorization store JSON at line {line_no}"
                    ) from exc

                event_type = event.get("type")
                if event_type == "GRANT":
                    signed = SignedAuthorization.from_dict(event["signed"])
                    if not self.authority.verify(signed):
                        raise AuthorizationTamperError(
                            f"invalid authorization signature at line {line_no}"
                        )
                    self._entries[signed.authorization.id] = StoredAuthorization(signed=signed)
                elif event_type == "CONSUME":
                    authorization_id = event.get("authorization_id")
                    current = self._entries.get(authorization_id)
                    if current is None:
                        raise AuthorizationTamperError(
                            f"consume references unknown authorization at line {line_no}"
                        )
                    self._entries[authorization_id] = StoredAuthorization(
                        signed=current.signed,
                        revoked=current.revoked,
                        revoked_at=current.revoked_at,
                        use_count=current.use_count + 1,
                    )
                elif event_type == "REVOKE":
                    authorization_id = event.get("authorization_id")
                    current = self._entries.get(authorization_id)
                    if current is None:
                        raise AuthorizationTamperError(
                            f"revocation references unknown authorization at line {line_no}"
                        )
                    self._entries[authorization_id] = StoredAuthorization(
                        signed=current.signed,
                        revoked=True,
                        revoked_at=event.get("revoked_at"),
                        use_count=current.use_count,
                    )
                else:
                    raise AuthorizationTamperError(
                        f"unknown authorization event at line {line_no}"
                    )

    def _append(self, event: dict) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n")

    def install(self, signed: SignedAuthorization) -> str:
        if not self.authority.verify(signed):
            raise AuthorizationTamperError("authorization signature verification failed")
        authorization_id = signed.authorization.id
        if authorization_id in self._entries:
            raise AuthorizationStoreError(f"authorization already exists: {authorization_id}")

        self._append({"type": "GRANT", "signed": signed.as_dict()})
        self._entries[authorization_id] = StoredAuthorization(signed=signed)
        return authorization_id

    def revoke(self, authorization_id: str) -> bool:
        current = self._entries.get(authorization_id)
        if current is None or current.revoked:
            return False
        revoked_at = utc_now()
        self._append(
            {
                "type": "REVOKE",
                "authorization_id": authorization_id,
                "revoked_at": revoked_at,
            }
        )
        self._entries[authorization_id] = StoredAuthorization(
            signed=current.signed,
            revoked=True,
            revoked_at=revoked_at,
            use_count=current.use_count,
        )
        return True

    def get(self, authorization_id: str) -> StoredAuthorization | None:
        return self._entries.get(authorization_id)

    def list_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._entries))

    def consume(self, authorization_id: str, *, now: datetime | None = None) -> bool:
        current = self._entries.get(authorization_id)
        if current is None or current.revoked:
            return False
        signed = current.signed
        if not self.authority.verify(signed):
            raise AuthorizationTamperError("authorization signature verification failed")
        now = now or datetime.now(timezone.utc)
        if signed.expires_at is not None and parse_time(signed.expires_at) <= now:
            return False
        max_uses = signed.authorization.max_uses
        if max_uses is not None and current.use_count >= max_uses:
            return False
        consumed_at = utc_now()
        self._append({
            "type": "CONSUME",
            "authorization_id": authorization_id,
            "consumed_at": consumed_at,
        })
        self._entries[authorization_id] = StoredAuthorization(
            signed=signed,
            revoked=current.revoked,
            revoked_at=current.revoked_at,
            use_count=current.use_count + 1,
        )
        return True

    def active_authorizations(self, *, now: datetime | None = None) -> tuple[Authorization, ...]:
        now = now or datetime.now(timezone.utc)
        active: list[Authorization] = []

        for entry in self._entries.values():
            if entry.revoked:
                continue
            signed = entry.signed
            if not self.authority.verify(signed):
                raise AuthorizationTamperError("authorization signature verification failed")
            if signed.expires_at is not None and parse_time(signed.expires_at) <= now:
                continue
            max_uses = signed.authorization.max_uses
            if max_uses is not None and entry.use_count >= max_uses:
                continue
            active.append(signed.authorization)

        return tuple(active)
