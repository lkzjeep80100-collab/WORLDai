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
