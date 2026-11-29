from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

sys.path.insert(0, str(SRC))

from checkpoint import (
    CheckpointAuthority,
    default_checkpoint_path,
    verify_checkpoint,
    verify_head_hash,
    write_checkpoint,
)
from events import CoreEvent, EventJournal, EventType
from tempfile import TemporaryDirectory


def make_event(text: str) -> CoreEvent:
    return CoreEvent(
        type=EventType.MESSAGE,
        payload={"text": text},
        source="checkpoint-test",
    )


with TemporaryDirectory() as tmp:
    base = Path(tmp)
    journal_path = base / "events.jsonl"
    key_path = base / "founder.journal.key"

    journal = EventJournal(journal_path)
    for index in range(4):
        journal.append(make_event(f"event {index}"))

    head = journal.head_state()
    assert head["record_count"] == 4
    assert head["last_event_id"] is not None
    hashes = journal.record_hashes()
    assert len(hashes) == 4
    assert hashes[-1] == head["head_hash"]
    print("HEAD STATE: OK")

    checkpoint = write_checkpoint(journal, key_path)
    assert checkpoint.record_count == 4
    assert default_checkpoint_path(journal_path).exists()
    stored = json.loads(
        default_checkpoint_path(journal_path).read_text(encoding="utf-8")
    )
    assert stored["signature"] == checkpoint.signature
    print("CHECKPOINT SNAPSHOT: OK")

    verified, new_records = verify_checkpoint(journal, key_path)
    assert verified.head_hash == checkpoint.head_hash
    assert new_records == 0
    print("CHECKPOINT VERIFY: OK")

    journal.append(make_event("after checkpoint"))
    verified, new_records = verify_checkpoint(journal, key_path)
    assert verified.record_count == 4
    assert new_records == 1
    print("FORWARD GROWTH ACCEPTED: OK")

    authority = CheckpointAuthority(key_path.read_bytes())
    forged = checkpoint.as_dict()
    forged["record_count"] = 2
    payload = {key: forged[key] for key in checkpoint.payload()}
    assert not authority.verify_payload(payload, forged["signature"])
    print("FORGED CHECKPOINT REJECTED BY SIGNATURE: OK")

with TemporaryDirectory() as tmp:
    base = Path(tmp)
    journal_path = base / "events.jsonl"
    key_path = base / "founder.journal.key"

    journal = EventJournal(journal_path)
    for index in range(5):
        journal.append(make_event(f"kept {index}"))
    write_checkpoint(journal, key_path)

    fresh = EventJournal(journal_path)
    try:
        verify_checkpoint(fresh, base / "missing.key")
        raise AssertionError("missing key was silently accepted")
    except ValueError as exc:
        assert "signing key not found" in str(exc)
    print("MISSING KEY FAILS CLOSED: OK")

with TemporaryDirectory() as tmp:
    base = Path(tmp)
    journal_path = base / "events.jsonl"
    key_path = base / "founder.journal.key"

    journal = EventJournal(journal_path)
    for index in range(5):
        journal.append(make_event(f"kept {index}"))
    checkpoint = write_checkpoint(journal, key_path)

    events = journal.read_all()
    lines = [
        json.dumps(
            {
                "schema_version": EventJournal.SCHEMA_VERSION,
                "id": event.id,
                "type": event.type.value,
                "payload": event.payload,
                "source": event.source,
                "created_at": event.created_at,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        for event in events[:3]
    ]
    journal_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    fresh = EventJournal(journal_path)
    try:
        verify_checkpoint(fresh, key_path)
        raise AssertionError("tail truncation was silently accepted")
    except ValueError as exc:
        assert "truncated below the anchored checkpoint" in str(exc)
    print("TAIL TRUNCATION DETECTED: OK")

    try:
        verify_head_hash(fresh, checkpoint.head_hash)
        raise AssertionError("truncated head was silently accepted")
    except ValueError as exc:
        assert "does not match the externally anchored value" in str(exc)
    print("EXTERNAL HEAD ANCHOR DETECTS TRUNCATION: OK")

with TemporaryDirectory() as tmp:
    base = Path(tmp)
    journal_path = base / "events.jsonl"
    key_path = base / "founder.journal.key"

    legacy = make_event("legacy")
    record = {
        "schema_version": EventJournal.SCHEMA_VERSION,
        "id": legacy.id,
        "type": legacy.type.value,
        "payload": legacy.payload,
        "source": legacy.source,
        "created_at": legacy.created_at,
    }
    journal_path.write_text(
        json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    journal = EventJournal(journal_path)
    journal.append(make_event("chained"))
    checkpoint = write_checkpoint(journal, key_path)
    assert checkpoint.record_count == 2

    lines = journal_path.read_text(encoding="utf-8").splitlines()
    legacy_line, chained_line = lines[0], lines[1]
    journal_path.write_text(
        "\n".join([legacy_line, chained_line, legacy_line]) + "\n",
        encoding="utf-8",
    )
    fresh = EventJournal(journal_path)
    try:
        fresh.head_state()
        raise AssertionError("legacy record after chained records was silently accepted")
    except ValueError as exc:
        assert "legacy event journal record after chained record" in str(exc)
    print("LEGACY AFTER CHAINED REJECTED: OK")

print("JOURNAL CHECKPOINT: PASS")
