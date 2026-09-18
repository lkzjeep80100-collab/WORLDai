from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import hashlib
import hmac
import json
import os
import secrets

from permissions import Authorization, RiskLevel


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_json(value: dict[str, Any]) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _authorization_payload(authorization: Authorization) -> dict[str, Any]:
    payload = asdict(authorization)
    payload["max_risk"] = int(authorization.max_risk)
    return payload


@dataclass(frozen=True)
class SignedAuthorization:
    authorization: Authorization
    authority_id: str
    issued_at: str
    expires_at: str | None
    signature: str

    def payload(self) -> dict[str, Any]:
        return {
            "authorization": _authorization_payload(self.authorization),
            "authority_id": self.authority_id,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
        }

    def as_dict(self) -> dict[str, Any]:
        return {**self.payload(), "signature": self.signature}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SignedAuthorization":
        raw = dict(data["authorization"])
        raw["max_risk"] = RiskLevel(raw["max_risk"])
        return cls(
            authorization=Authorization(**raw),
            authority_id=data["authority_id"],
            issued_at=data["issued_at"],
            expires_at=data.get("expires_at"),
            signature=data["signature"],
        )


class AuthorizationSignatureError(PermissionError):
    pass


class AuthorizationAuthority:
    """
    Local approval authority for the Termux prototype.

    The secret MUST stay outside Git. Android Keystore / hardware-backed
    signing should replace this file-backed key in the native runtime.
    """

    KEY_BYTES = 32

    def __init__(self, secret: bytes, *, authority_id: str = "founder-local-v1") -> None:
        if len(secret) < self.KEY_BYTES:
            raise ValueError("authorization secret must be at least 32 bytes")
        self._secret = bytes(secret)
        self.authority_id = authority_id

    @classmethod
    def open_or_create(
        cls,
        path: str | Path,
        *,
        authority_id: str = "founder-local-v1",
    ) -> "AuthorizationAuthority":
        key_path = Path(path)
        key_path.parent.mkdir(parents=True, exist_ok=True)

        if key_path.exists():
            secret = key_path.read_bytes()
        else:
            secret = secrets.token_bytes(cls.KEY_BYTES)
            fd = os.open(
                key_path,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
            )
            try:
                os.write(fd, secret)
            finally:
                os.close(fd)

        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass

        return cls(secret, authority_id=authority_id)

    def _sign_payload(self, payload: dict[str, Any]) -> str:
        return hmac.new(
            self._secret,
            _canonical_json(payload),
            hashlib.sha256,
        ).hexdigest()

    def issue(
        self,
        authorization: Authorization,
        *,
        expires_at: str | None = None,
    ) -> SignedAuthorization:
        issued_at = utc_now()
        unsigned = {
            "authorization": _authorization_payload(authorization),
            "authority_id": self.authority_id,
            "issued_at": issued_at,
            "expires_at": expires_at,
        }
        return SignedAuthorization(
            authorization=authorization,
            authority_id=self.authority_id,
            issued_at=issued_at,
            expires_at=expires_at,
            signature=self._sign_payload(unsigned),
        )

    def verify(self, signed: SignedAuthorization) -> bool:
        if signed.authority_id != self.authority_id:
            return False
        expected = self._sign_payload(signed.payload())
        return hmac.compare_digest(expected, signed.signature)
