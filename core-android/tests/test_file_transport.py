from pathlib import Path
import json
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core-android" / "src"))

from file_transport import AndroidFileTransport

calls = []


def execute(tool, arguments):
    calls.append((tool, dict(arguments)))
    return {
        "tool": tool,
        "status": "COMPLETED",
        "arguments": arguments,
    }


with tempfile.TemporaryDirectory() as tmpdir:
    state = Path(tmpdir)
    transport = AndroidFileTransport(state, execute=execute)

    request = {
        "id": "request-1",
        "tool": "android.foreground.package",
        "arguments": {},
    }
    request_path = transport.inbox / "request-1.json"
    request_path.write_text(json.dumps(request), encoding="utf-8")

    assert transport.process_pending() == 1
    response = json.loads(
        (transport.responses / "request-1.json").read_text(
            encoding="utf-8"
        )
    )
    assert response["status"] == "OK"
    assert calls == [("android.foreground.package", {})]
    assert not request_path.exists()
    assert (transport.processed / "request-1.json").exists()
    print("FILE TRANSPORT ALLOWED TOOL: OK")

    blocked = {
        "id": "request-2",
        "tool": "shell.exec",
        "arguments": {"command": "anything"},
    }
    blocked_path = transport.inbox / "request-2.json"
    blocked_path.write_text(json.dumps(blocked), encoding="utf-8")
    assert transport.process_pending() == 1
    blocked_response = json.loads(
        (transport.responses / "request-2.json").read_text(
            encoding="utf-8"
        )
    )
    assert blocked_response["status"] == "ERROR"
    assert len(calls) == 1
    print("ARBITRARY TOOL TRANSPORT BLOCKED: OK")

    replay = {
        "id": "request-1",
        "tool": "android.ui.action",
        "arguments": {
            "kind": "tap",
            "expected_package": "com.example",
            "x": 1,
            "y": 1,
        },
    }
    replay_path = transport.inbox / "request-1.json"
    replay_path.write_text(json.dumps(replay), encoding="utf-8")
    assert transport.process_pending() == 1
    assert len(calls) == 1
    print("REQUEST ID REPLAY DOES NOT REEXECUTE: OK")

print("ANDROID FILE TRANSPORT: PASS")
