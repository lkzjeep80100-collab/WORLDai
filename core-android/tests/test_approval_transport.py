from pathlib import Path
import json
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core-android" / "src"))

from approval_transport import ApprovalFileTransport


with tempfile.TemporaryDirectory() as tmp:
    state = Path(tmp)
    calls = []

    def approve(task_id: str, approval_id: str) -> str:
        calls.append((task_id, approval_id))
        return "auth-test-123"

    transport = ApprovalFileTransport(state, approve=approve)
    valid = transport.inbox / "approve-001.json"
    valid.write_text(
        json.dumps(
            {
                "id": "approve-001",
                "task_id": "123e4567-e89b-12d3-a456-426614174000",
                "decision": "APPROVE_ONCE",
            }
        ),
        encoding="utf-8",
    )
    result = transport.process_path(valid)
    assert result["status"] == "APPROVED"
    assert result["authorization_id"] == "auth-test-123"
    assert calls == [
        ("123e4567-e89b-12d3-a456-426614174000", "approve-001")
    ]
    assert not valid.exists()
    assert (transport.processed / valid.name).is_file()
    print("APPROVAL TRANSPORT VALID REQUEST: OK")
    unexpected = transport.inbox / "approve-unexpected.json"
    unexpected.write_text(
        json.dumps(
            {
                "id": "approve-unexpected",
                "task_id": "123e4567-e89b-12d3-a456-426614174000",
                "decision": "APPROVE_ONCE",
                "tool": "terminal.python_test",
            }
        ),
        encoding="utf-8",
    )
    before = list(calls)
    rejected = transport.process_path(unexpected)
    assert rejected["status"] == "ERROR"
    assert "unsupported approval fields" in rejected["error"]
    assert calls == before
    print("APPROVAL TRANSPORT CANNOT CHOOSE TOOL: OK")
    invalid = transport.inbox / "approve-invalid.json"
    invalid.write_text(
        json.dumps(
            {
                "id": "approve-invalid",
                "task_id": "123e4567-e89b-12d3-a456-426614174000",
                "decision": "DENY",
            }
        ),
        encoding="utf-8",
    )
    before = list(calls)
    rejected = transport.process_path(invalid)
    assert rejected["status"] == "ERROR"
    assert "APPROVE_ONCE" in rejected["error"]
    assert calls == before
    print("APPROVAL TRANSPORT DECISION BOUNDED: OK")

print("CORE APPROVAL TRANSPORT: PASS")
