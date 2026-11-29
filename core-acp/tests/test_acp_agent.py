from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-acp" / "src",
    ROOT / "core-bridge" / "src",
):
    sys.path.insert(0, str(path))

from acp_agent import AcpAgent


class StubService:
    def __init__(self, outcome: dict) -> None:
        self.outcome = outcome
        self.calls: list[str] = []

    def message(self, text: str) -> dict:
        self.calls.append(text)
        return self.outcome


sent: list[dict] = []


def writer(message: dict) -> None:
    sent.append(message)


def completed_outcome() -> dict:
    return {
        "status": "COMPLETED",
        "message": "Donne-moi l'état du projet WORLDai",
        "intent": "PROJECT_STATUS",
        "tool": "project.status",
        "route_id": "route-1",
        "memory_record_id": "mem-1",
        "verification": "ok",
        "result": {"project": "WORLDai", "all_expected_present": True},
    }


agent = AcpAgent(StubService(completed_outcome()), writer=writer)

init = agent.handle(
    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
)
assert init["id"] == 1
assert init["result"]["protocolVersion"] == 1
assert init["result"]["agentCapabilities"]["loadSession"] is False
assert init["result"]["authMethods"] == []
print("INITIALIZE HANDSHAKE: OK")

new = agent.handle(
    {"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": "."}}
)
session_id = new["result"]["sessionId"]
assert session_id in agent.sessions
assert new["result"]["modes"]["current"] == "core"
print("SESSION NEW: OK")

prompt = agent.handle(
    {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "session/prompt",
        "params": {
            "sessionId": session_id,
            "prompt": [
                {"type": "text", "text": "Donne-moi l'état du projet"},
            ],
        },
    }
)
assert prompt["result"]["stopReason"] == "end_turn"
updates = [
    m for m in sent if m.get("method") == "session/update"
]
assert updates, "expected at least one session/update notification"
chunk = updates[-1]["params"]["update"]
assert chunk["sessionUpdate"] == "agent_message_chunk"
assert chunk["contentBlock"]["type"] == "text"
assert "COMPLETED" in chunk["contentBlock"]["text"]
assert "WORLDai" in chunk["contentBlock"]["text"]
print("PROMPT STREAMS AGENT MESSAGE CHUNK: OK")

unknown = agent.handle(
    {"jsonrpc": "2.0", "id": 4, "method": "session/load", "params": {}}
)
assert unknown["error"]["code"] == -32601
notification_only = agent.handle(
    {"jsonrpc": "2.0", "method": "session/cancel", "params": {}}
)
assert notification_only is None
print("UNSUPPORTED METHOD AND BARE NOTIFICATION HANDLED: OK")

bad_empty = agent.handle(
    {
        "jsonrpc": "2.0",
        "id": 5,
        "method": "session/prompt",
        "params": {"sessionId": session_id, "prompt": []},
    }
)
assert bad_empty["error"]["code"] == -32602
bad_session = agent.handle(
    {
        "jsonrpc": "2.0",
        "id": 6,
        "method": "session/prompt",
        "params": {"sessionId": "nope", "prompt": [{"type": "text", "text": "x"}]},
    }
)
assert bad_session["error"]["code"] == -32602
print("INVALID PROMPTS RETURN PROTOCOL ERRORS: OK")

permission_service = StubService(
    {
        "status": "PERMISSION_REQUIRED",
        "message": "write a file",
        "intent": "PROJECT_WRITE",
        "tool": "file.write",
        "route_id": "route-2",
        "memory_record_id": None,
        "verification": None,
        "result": None,
    }
)
permission_agent = AcpAgent(permission_service, writer=writer)
permission_agent.handle(
    {"jsonrpc": "2.0", "id": 7, "method": "session/new", "params": {}}
)
outcome = permission_agent.handle(
    {
        "jsonrpc": "2.0",
        "id": 8,
        "method": "session/prompt",
        "params": {
            "sessionId": "core-1",
            "prompt": [{"type": "text", "text": "write a file"}],
        },
    }
)
assert outcome["result"]["stopReason"] == "end_turn"
last_chunk = [
    m
    for m in sent
    if m.get("method") == "session/update"
][-1]["params"]["update"]["contentBlock"]["text"]
assert "PERMISSION_REQUIRED" in last_chunk
assert "signed founder grant" in last_chunk
assert "auto-approved" not in last_chunk
print("PERMISSION REQUIRED REPORTED HONESTLY, NEVER AUTO-APPROVED: OK")

framed = agent.process_line(
    json.dumps({"jsonrpc": "2.0", "id": 9, "method": "initialize", "params": {}})
)
assert framed is not None and json.loads(framed)["id"] == 9
assert agent.process_line("   ") is None
assert agent.process_line("[1,2,3]") is None
print("NDJSON FRAMING: OK")

print("CORE ACP ADAPTER: ALL TESTS PASSED")
