from pathlib import Path
import json
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core-android" / "src"))

from mission_transport import MissionFileTransport


submitted = []


def submit(goal: str, mission_id: str) -> str:
    submitted.append((goal, mission_id))
    return f"task-{mission_id}"


with tempfile.TemporaryDirectory() as tmpdir:
    state = Path(tmpdir)
    transport = MissionFileTransport(state, submit=submit)

    good = transport.inbox / "mission-1.json"
    good.write_text(
        json.dumps({
            "id": "mission-1",
            "goal": "Analyse WORLDai",
        }),
        encoding="utf-8",
    )
    assert transport.process_pending() == 1
    response = json.loads(
        (transport.responses / "mission-1.json").read_text(
            encoding="utf-8"
        )
    )
    assert response["status"] == "ACCEPTED"
    assert response["task_id"] == "task-mission-1"
    assert submitted == [("Analyse WORLDai", "mission-1")]
    assert (transport.processed / "mission-1.json").is_file()
    print("NARROW MISSION ACCEPTED: OK")

    bad = transport.inbox / "mission-2.json"
    bad.write_text(
        json.dumps({
            "id": "mission-2",
            "goal": "Do something",
            "tool": "android.ui.action",
            "risk": 0,
        }),
        encoding="utf-8",
    )
    transport.process_pending()
    rejected = json.loads(
        (transport.responses / "mission-2.json").read_text(
            encoding="utf-8"
        )
    )
    assert rejected["status"] == "ERROR"
    assert len(submitted) == 1
    print("MISSION CANNOT CHOOSE TOOL OR RISK: OK")

print("CORE MISSION TRANSPORT: PASS")
