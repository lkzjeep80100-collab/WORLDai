from pathlib import Path
import json
import sys


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
ADAPTERS = ROOT / "adapters"
DATA = ROOT / "data"

sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ADAPTERS))

from sqlite_adapter import SQLiteMemoryStorage


DB = DATA / "persistence-test.db"
STATE = DATA / "persistence-test-state.json"

state = json.loads(STATE.read_text(encoding="utf-8"))

old_id = state["old_id"]
new_id = state["new_id"]

with SQLiteMemoryStorage(DB) as storage:

    assert storage.count() == 2

    old = storage.get(old_id)
    new = storage.get(new_id)

    assert old is not None
    assert new is not None

    assert old.status == "superseded"
    assert new.status == "current"

    assert new.supersedes == old.id

    current = storage.search(
        domain="PROJECTS",
        layer="operational",
        status="current",
    )

    assert len(current) == 1
    assert current[0].id == new.id

    history = storage.history(new.id)

    assert len(history) == 2
    assert history[0].id == new.id
    assert history[1].id == old.id

print("PROCESS 2: READ OK")
print("PERSISTENCE AFTER RESTART: OK")
print("SUPERSEDES HISTORY: OK")
print("OLD RECORD PRESERVED: OK")
print("CORE MEMORY STORAGE: PASS")
