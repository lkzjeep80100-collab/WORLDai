from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import hashlib
import hmac
import json
import os
import secrets

from events import EventJournal


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_json(value: dict[str, Any]) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


class CheckpointAuthority:
    """
    Local signing authority for journal head checkpoints.

    Same file-backed key pattern as the founder authorization authority:
    the secret stays outside Git and hardware-backed signing (Android
    Keystore) remains the planned replacement.
    """

    KEY_BYTES = 32

    def __init__(self, secret: bytes, *, authority_id: str = "founder-local-v1") -> None:
        if len(secret) < self.KEY_BYTES:
            raise ValueError("checkpoint secret must be at least 32 bytes")
        self._secret = bytes(secret)
        self.authority_id = authority_id

    @classmethod
    def open_or_create(
        cls,
        path: str | Path,
        *,
        authority_id: str = "founder-local-v1",
    ) -> "CheckpointAuthority":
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

    def sign_payload(self, payload: dict[str, Any]) -> str:
        return hmac.new(
            self._secret,
            _canonical_json(payload),
            hashlib.sha256,
        ).hexdigest()

    def verify_payload(self, payload: dict[str, Any], signature: str) -> bool:
        expected = self.sign_payload(payload)
        return hmac.compare_digest(expected, signature)


@dataclass(frozen=True)
class JournalCheckpoint:
    journal: str
    head_hash: str
    last_event_id: str | None
    record_count: int
    authority_id: str
    created_at: str
    signature: str

    def payload(self) -> dict[str, Any]:
        return {
            "journal": self.journal,
            "head_hash": self.head_hash,
            "last_event_id": self.last_event_id,
            "record_count": self.record_count,
            "authority_id": self.authority_id,
            "created_at": self.created_at,
        }

    def as_dict(self) -> dict[str, Any]:
        return {**self.payload(), "signature": self.signature}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "JournalCheckpoint":
        expected = {"journal", "head_hash", "last_event_id", "record_count", "authority_id", "created_at", "signature"}
        if set(data) != expected:
            raise ValueError("invalid journal checkpoint fields")
        return cls(
            journal=str(data["journal"]),
            head_hash=str(data["head_hash"]),
            last_event_id=data["last_event_id"],
            record_count=int(data["record_count"]),
            authority_id=str(data["authority_id"]),
            created_at=str(data["created_at"]),
            signature=str(data["signature"]),
        )


def default_checkpoint_path(journal_path: str | Path) -> Path:
    return Path(str(journal_path) + ".checkpoint.json")


def write_checkpoint(
    journal: EventJournal,
    key_path: str | Path,
    *,
    checkpoint_path: str | Path | None = None,
    authority_id: str = "founder-local-v1",
) -> JournalCheckpoint:
    """Snapshot and sign the current verified head of the journal."""
    head = journal.head_state()
    authority = CheckpointAuthority.open_or_create(key_path, authority_id=authority_id)
    unsigned = JournalCheckpoint(
        journal=str(journal.path),
        head_hash=head["head_hash"],
        last_event_id=head["last_event_id"],
        record_count=head["record_count"],
        authority_id=authority.authority_id,
        created_at=utc_now(),
        signature="",
    )
    checkpoint = replace(unsigned, signature=authority.sign_payload(unsigned.payload()))
    target = Path(checkpoint_path) if checkpoint_path else default_checkpoint_path(journal.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, _canonical_json(checkpoint.as_dict()) + b"\n")
        os.fsync(fd)
    finally:
        os.close(fd)
    return checkpoint


def verify_checkpoint(
    journal: EventJournal,
    key_path: str | Path,
    *,
    checkpoint_path: str | Path | None = None,
    authority_id: str = "founder-local-v1",
) -> tuple[JournalCheckpoint, int]:
    """Verify a signed checkpoint against the live journal.

    The anchored record must still exist unchanged at its recorded position;
    records appended after the checkpoint are allowed. Returns the checkpoint
    and the number of new records since it was taken.
    """
    target = Path(checkpoint_path) if checkpoint_path else default_checkpoint_path(journal.path)
    if not target.exists():
        raise ValueError(
            f"no journal checkpoint found at {target}: take a snapshot first"
        )
    data = json.loads(target.read_text(encoding="utf-8"))
    checkpoint = JournalCheckpoint.from_dict(data)

    key_file = Path(key_path)
    if not key_file.exists():
        raise ValueError(f"checkpoint signing key not found at {key_file}")
    authority = CheckpointAuthority(key_file.read_bytes(), authority_id=authority_id)
    if checkpoint.authority_id != authority.authority_id:
        raise ValueError("checkpoint was signed by a different authority")
    if not authority.verify_payload(checkpoint.payload(), checkpoint.signature):
        raise ValueError("journal checkpoint signature is invalid")

    head = journal.head_state()
    if head["record_count"] < checkpoint.record_count:
        raise ValueError(
            "journal truncated below the anchored checkpoint: "
            f"{head['record_count']} records present, {checkpoint.record_count} anchored"
        )
    hashes = journal.record_hashes()
    anchored_hash = hashes[checkpoint.record_count - 1]
    if anchored_hash != checkpoint.head_hash:
        raise ValueError(
            "journal diverged from the anchored checkpoint: "
            "record history was rewritten"
        )
    if checkpoint.last_event_id is not None:
        anchored_event = journal.read_all()[checkpoint.record_count - 1]
        if anchored_event.id != checkpoint.last_event_id:
            raise ValueError(
                "journal diverged from the anchored checkpoint: "
                "anchored event id changed"
            )
    return checkpoint, head["record_count"] - checkpoint.record_count


def verify_head_hash(journal: EventJournal, expected_head_hash: str) -> None:
    """Verify the live journal head against an externally recorded head hash."""
    head = journal.head_state()
    if not hmac.compare_digest(head["head_hash"], expected_head_hash):
        raise ValueError(
            "journal head hash does not match the externally anchored value"
        )
