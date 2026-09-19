from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

sys.path.insert(0, str(SRC))

from events import EventType
from lifecycle import CoreState
from runtime import CoreRuntime


runtime = CoreRuntime()

observed = []

runtime.events.subscribe_all(
    lambda event: observed.append(event)
)

runtime.start()

assert runtime.running is True
assert runtime.lifecycle.state == CoreState.LISTEN

print("RUNTIME START: OK")


runtime.emit(
    EventType.MESSAGE,
    payload={"text": "Build WorldAI"},
    source="founder",
)

assert any(
    event.type == EventType.MESSAGE
    for event in observed
)

print("MESSAGE RECEIVED: OK")


runtime.transition(CoreState.THINK)
runtime.transition(CoreState.PLAN)
runtime.transition(CoreState.ASK)
runtime.transition(CoreState.ACT)
runtime.transition(CoreState.VERIFY)
runtime.transition(CoreState.REMEMBER)

assert runtime.lifecycle.state == CoreState.REMEMBER

print("RUNTIME LIFECYCLE: OK")


state_changes = [
    event
    for event in observed
    if event.type == EventType.STATE_CHANGED
]

assert len(state_changes) >= 7

print("STATE EVENTS: OK")


runtime.stop()

assert runtime.running is False
assert runtime.lifecycle.state == CoreState.SLEEP

assert any(
    event.type == EventType.RUNTIME_STARTED
    for event in observed
)

assert any(
    event.type == EventType.RUNTIME_STOPPED
    for event in observed
)

print("SAFE STOP: OK")
print("CORE RUNTIME: PASS")


from tempfile import TemporaryDirectory
from events import EventJournal

with TemporaryDirectory() as tmp:
    journal_path = Path(tmp) / "runtime-events.jsonl"
    durable_runtime = CoreRuntime(journal_path)
    durable_runtime.start()
    durable_runtime.emit(
        EventType.MESSAGE,
        payload={"text": "durable runtime"},
        source="test",
    )
    durable_runtime.stop()
    persisted = EventJournal(journal_path).read_all()
    assert any(item.type == EventType.RUNTIME_STARTED for item in persisted)
    assert any(item.type == EventType.MESSAGE for item in persisted)
    assert any(item.type == EventType.RUNTIME_STOPPED for item in persisted)
    assert persisted[-1].type == EventType.RUNTIME_STOPPED
    print("RUNTIME DURABLE EVENT JOURNAL: OK")
