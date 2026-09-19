from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

sys.path.insert(0, str(SRC))

from events import CoreEvent, EventBus, EventType


bus = EventBus()

messages = []
all_events = []


def on_message(event):
    messages.append(event)


def observe(event):
    all_events.append(event)


bus.subscribe(EventType.MESSAGE, on_message)
bus.subscribe_all(observe)

event = CoreEvent(
    type=EventType.MESSAGE,
    payload={"text": "Hello CORE"},
    source="test",
)

bus.publish(event)

assert len(messages) == 1
assert messages[0].payload["text"] == "Hello CORE"

assert len(all_events) == 1
assert all_events[0].id == event.id

print("MESSAGE EVENT: OK")
print("WILDCARD OBSERVER: OK")


nested = []


def on_task(event):
    nested.append(event.type)

    bus.publish(
        CoreEvent(
            type=EventType.TASK_COMPLETED,
            payload={"parent": event.id},
            source="test-handler",
        )
    )


def on_completed(event):
    nested.append(event.type)


bus.subscribe(EventType.PROJECT_CHANGED, on_task)
bus.subscribe(EventType.TASK_COMPLETED, on_completed)

bus.publish(
    CoreEvent(
        type=EventType.PROJECT_CHANGED,
        payload={"project": "WorldAI"},
        source="test",
    )
)

assert nested == [
    EventType.PROJECT_CHANGED,
    EventType.TASK_COMPLETED,
]

print("NESTED EVENT: OK")
print("EVENT BUS: PASS")


from tempfile import TemporaryDirectory
from events import EventJournal

with TemporaryDirectory() as tmp:
    journal_path = Path(tmp) / "events.jsonl"
    durable_bus = EventBus(EventJournal(journal_path))
    first = CoreEvent(
        type=EventType.MESSAGE,
        payload={"text": "persist me"},
        source="journal-test",
    )
    second = CoreEvent(
        type=EventType.TASK_COMPLETED,
        payload={"task": "abc"},
        source="journal-test",
    )
    durable_bus.publish(first)
    durable_bus.publish(second)

    assert journal_path.is_file()
    restored = EventJournal(journal_path).read_all()
    assert [item.id for item in restored] == [first.id, second.id]
    assert restored[0].payload == {"text": "persist me"}
    print("DURABLE EVENT JOURNAL: OK")

    replayed = []
    count = durable_bus.replay(
        replayed.append,
        event_types={EventType.TASK_COMPLETED},
    )
    assert count == 1
    assert [item.id for item in replayed] == [second.id]
    assert len(EventJournal(journal_path).read_all()) == 2
    print("EVENT REPLAY WITHOUT REPUBLISH: OK")

    with journal_path.open("a", encoding="utf-8") as handle:
        handle.write("{broken-json\n")
    try:
        EventJournal(journal_path).read_all()
    except ValueError as exc:
        assert "invalid event journal JSON" in str(exc)
    else:
        raise AssertionError("corrupt event journal was silently accepted")
    print("CORRUPT EVENT JOURNAL FAILS CLOSED: OK")

print("EVENT JOURNAL: PASS")
