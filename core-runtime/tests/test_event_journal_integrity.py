from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

sys.path.insert(0, str(SRC))

from events import CoreEvent, EventJournal, EventType
from tempfile import TemporaryDirectory


def make_event(text: str) -> CoreEvent:
    return CoreEvent(
        type=EventType.MESSAGE,
        payload={"text": text},
        source="journal-integrity-test",
    )


with TemporaryDirectory() as tmp:
    journal_path = Path(tmp) / "events.jsonl"
    journal = EventJournal(journal_path)
    first = make_event("one")
    second = make_event("two")
    third = make_event("three")
    journal.append(first)
    journal.append(second)
    journal.append(third)

    restored = EventJournal(journal_path).read_all()
    assert [item.id for item in restored] == [first.id, second.id, third.id]

    lines = journal_path.read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    assert all("integrity" in record for record in records)
    assert records[1]["integrity"]["prev_hash"] == records[0]["integrity"]["hash"]
    assert records[2]["integrity"]["prev_hash"] == records[1]["integrity"]["hash"]
    print("HASH CHAIN: OK")

    tampered = list(lines)
    payload = json.loads(tampered[1])
    payload["payload"]["text"] = "tampered"
    tampered[1] = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    journal_path.write_text("\n".join(tampered) + "\n", encoding="utf-8")
    try:
        EventJournal(journal_path).read_all()
        raise AssertionError("tampered record was silently accepted")
    except ValueError as exc:
        assert "integrity mismatch" in str(exc)
    print("TAMPERED RECORD DETECTED: OK")

    journal_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    forged = list(lines)
    record = json.loads(forged[1])
    record["integrity"]["prev_hash"] = "f" * 64
    forged[1] = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    journal_path.write_text("\n".join(forged) + "\n", encoding="utf-8")
    try:
        EventJournal(journal_path).read_all()
        raise AssertionError("forged chain reference was silently accepted")
    except ValueError:
        print("FORGED CHAIN REFERENCE DETECTED: OK")

    journal_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    truncated = lines[:1] + lines[2:]
    journal_path.write_text("\n".join(truncated) + "\n", encoding="utf-8")
    try:
        EventJournal(journal_path).read_all()
        raise AssertionError("removed record was silently accepted")
    except ValueError as exc:
        assert "chain broken" in str(exc)
    print("REMOVED RECORD DETECTED: OK")

with TemporaryDirectory() as tmp:
    journal_path = Path(tmp) / "events.jsonl"
    journal = EventJournal(journal_path, max_bytes=200, sealed_retention=3)
    written = [make_event(f"event {index}") for index in range(12)]
    for event in written:
        journal.append(event)

    segments = sorted(
        journal_path.parent.glob("events-*.jsonl"),
    )
    assert journal_path.exists()
    assert len(segments) >= 2
    assert len(segments) <= 3

    restored = EventJournal(journal_path).read_all()
    retained_ids = [item.id for item in restored]
    assert retained_ids == [event.id for event in written[-len(restored):]]
    assert len(retained_ids) < len(written)
    print("ROTATION AND RETENTION: OK")

    compacted = journal.compact()
    assert compacted > 0
    after = sorted(journal_path.parent.glob("events-*.jsonl"))
    assert len(after) == 1
    compacted_ids = [item.id for item in EventJournal(journal_path).read_all()]
    assert compacted_ids == retained_ids
    print("COMPACTION: OK")

with TemporaryDirectory() as tmp:
    journal_path = Path(tmp) / "events.jsonl"
    legacy = make_event("legacy record")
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
    newest = make_event("new record")
    journal.append(newest)

    restored = EventJournal(journal_path).read_all()
    assert [item.id for item in restored] == [legacy.id, newest.id]
    lines = journal_path.read_text(encoding="utf-8").splitlines()
    assert "integrity" not in json.loads(lines[0])
    assert "integrity" in json.loads(lines[1])
    print("LEGACY JOURNAL COMPATIBILITY: OK")

print("EVENT JOURNAL INTEGRITY: PASS")
