from pathlib import Path
import json
import sys


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
ADAPTERS = ROOT / "adapters"
DATA = ROOT / "data"

sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ADAPTERS))

from memory_engine import MemoryEngine
from sqlite_adapter import SQLiteMemoryStorage


DB = DATA / "persistence-test.db"
STATE = DATA / "persistence-test-state.json"

for suffix in ("", "-wal", "-shm"):
    candidate = Path(str(DB) + suffix)
    if candidate.exists():
        candidate.unlink()

if STATE.exists():
    STATE.unlink()


engine = MemoryEngine()

first = engine.create_record(
    domain="PROJECTS",
    layer="operational",
    title="WORLDai CORE Runtime",
    value={
        "state": "memory persistence test",
        "purpose": "verify continuity across process restart",
    },
    source_type="system",
    confidence=1.0,
    tags=["worldai", "core", "test"],
)

with SQLiteMemoryStorage(DB) as storage:
    storage.save(first)

    second = engine.create_record(
        domain="PROJECTS",
        layer="operational",
        title="WORLDai CORE Runtime",
        value={
            "state": "memory persistence verified candidate",
            "purpose": "preserve previous state through supersedes",
        },
        source_type="system",
        confidence=1.0,
        supersedes=first.id,
        tags=["worldai", "core", "test"],
    )

    storage.save(second)

    assert storage.count() == 2

STATE.write_text(
    json.dumps(
        {
            "old_id": first.id,
            "new_id": second.id,
        },
        indent=2,
    ),
    encoding="utf-8",
)

print("PROCESS 1: WRITE OK")
print("OLD:", first.id)
print("NEW:", second.id)
print("DATABASE CLOSED")
