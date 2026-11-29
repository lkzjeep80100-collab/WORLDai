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

assert not [
    m for m in sent if m.get("method") == "session/request_permission"
]
print("NO PERMISSION ROUND TRIP WITHOUT APPROVER (v0.1 BEHAVIOR): OK")


class QueueService:
    def __init__(self, outcomes) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[str] = []
        self.actor = "external:acp"

    def message(self, text: str) -> dict:
        self.calls.append(text)
        return self.outcomes.pop(0)


class StubApprover:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def approve_once(self, tool, arguments, *, actor) -> str:
        self.calls.append((tool, arguments, actor))
        return "auth-1"


class FailingApprover:
    def approve_once(self, tool, arguments, *, actor) -> str:
        raise PermissionError("risk level not eligible")


def permission_outcome() -> dict:
    return {
        "status": "PERMISSION_REQUIRED",
        "message": "write a file",
        "intent": "PROJECT_WRITE",
        "tool": "workflow.change",
        "route_id": "route-2",
        "memory_record_id": None,
        "verification": None,
        "result": None,
        "arguments": {"service": "service-A"},
        "permission_risk": 2,
    }


def client_response(option_id: str) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "outcome": {"outcome": "selected", "optionId": option_id}
        },
    }


def run_permission_scenario(responses, approver):
    responses = list(responses)
    service = QueueService([permission_outcome(), completed_outcome()])
    local_sent: list[dict] = []
    agent = AcpAgent(
        service,
        writer=local_sent.append,
        reader=lambda: responses.pop(0) if responses else None,
        approver=approver,
    )
    agent.handle({"jsonrpc": "2.0", "id": 1, "method": "session/new", "params": {}})
    result = agent.handle(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "session/prompt",
            "params": {
                "sessionId": "core-1",
                "prompt": [{"type": "text", "text": "write a file"}],
            },
        }
    )
    return agent, service, local_sent, result


approver = StubApprover()
agent, service, local_sent, result = run_permission_scenario(
    [client_response("allow_once")], approver
)
requests = [
    m for m in local_sent
    if m.get("method") == "session/request_permission"
]
assert len(requests) == 1
request = requests[0]
assert request["id"] == 1
assert request["params"]["sessionId"] == "core-1"
assert [
    option["id"] for option in request["params"]["options"]
] == ["allow_once", "reject_once"]
assert request["params"]["toolCall"]["toolCallId"] == "route-2"
assert approver.calls == [
    ("workflow.change", {"service": "service-A"}, "external:acp")
]
assert service.calls == ["write a file", "write a file"]
assert result["result"]["stopReason"] == "end_turn"
final_chunk = [
    m for m in local_sent if m.get("method") == "session/update"
][-1]["params"]["update"]["contentBlock"]["text"]
assert "COMPLETED" in final_chunk
assert "WORLDai" in final_chunk
print("ALLOW_ONCE RELAYS CHOICE, SIGNS GRANT, RETRIES ONCE: OK")

agent, service, local_sent, result = run_permission_scenario(
    [], StubApprover()
)
assert result["result"]["stopReason"] == "refusal"
assert len(service.calls) == 1
requests = [
    m for m in local_sent
    if m.get("method") == "session/request_permission"
]
assert len(requests) == 1
last_chunk = [
    m for m in local_sent if m.get("method") == "session/update"
][-1]["params"]["update"]["contentBlock"]["text"]
assert "permission declined by client" in last_chunk
print("EOF DURING ROUND TRIP IS AN HONEST REFUSAL: OK")

agent, service, local_sent, result = run_permission_scenario(
    [client_response("reject_once")], StubApprover()
)
assert result["result"]["stopReason"] == "refusal"
assert len(service.calls) == 1
last_chunk = [
    m for m in local_sent if m.get("method") == "session/update"
][-1]["params"]["update"]["contentBlock"]["text"]
assert "permission declined by client" in last_chunk
print("REJECT_ONCE IS AN HONEST REFUSAL: OK")

agent, service, local_sent, result = run_permission_scenario(
    [client_response("allow_once")], FailingApprover()
)
assert result["result"]["stopReason"] == "refusal"
assert len(service.calls) == 1
last_chunk = [
    m for m in local_sent if m.get("method") == "session/update"
][-1]["params"]["update"]["contentBlock"]["text"]
assert "approval refused" in last_chunk
assert "risk level not eligible" in last_chunk
print("FAILED GRANT IS REPORTED HONESTLY, NEVER RETRIED: OK")

print("CORE ACP ADAPTER: ALL TESTS PASSED")
