from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable
import json
import os
import re
import time


APPROVAL_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
TASK_ID = re.compile(r"^[A-Za-z0-9-]{1,128}$")
MAX_FILE_BYTES = 16 * 1024


class ApprovalTransportError(RuntimeError):
    pass


@dataclass(frozen=True)
class ApprovalRequest:
    id: str
    task_id: str
    decision: str

    @classmethod
    def from_dict(cls, raw: dict) -> "ApprovalRequest":
        unknown = set(raw) - {"id", "task_id", "decision"}
        if unknown:
            raise ApprovalTransportError(
                f"unsupported approval fields: {sorted(unknown)}"
            )
        approval_id = raw.get("id")
        task_id = raw.get("task_id")
        decision = raw.get("decision")
        if not isinstance(approval_id, str) or not APPROVAL_ID.fullmatch(approval_id):
            raise ApprovalTransportError("invalid approval id")
        if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id):
            raise ApprovalTransportError("invalid task id")
        if decision != "APPROVE_ONCE":
            raise ApprovalTransportError(
                "decision must be APPROVE_ONCE"
            )
        return cls(
            id=approval_id,
            task_id=task_id,
            decision=decision,
        )


class ApprovalFileTransport:
    """
    Narrow human-approval ingress for already-persisted WAITING_PERMISSION tasks.

    The request may choose only a task id and APPROVE_ONCE. Tool name, risk,
    destination and permission scope are recomputed inside CORE.
    """
    def __init__(
        self,
        state_dir: str | Path,
        *,
        approve: Callable[[str, str], str],
    ) -> None:
        self.root = Path(state_dir) / "approvals"
        self.inbox = self.root / "inbox"
        self.responses = self.root / "responses"
        self.processed = self.root / "processed"
        for path in (self.inbox, self.responses, self.processed):
            path.mkdir(parents=True, exist_ok=True)
        self.approve = approve

    @staticmethod
    def _atomic(path: Path, payload: dict) -> None:
        temp = path.with_suffix(".tmp")
        temp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temp, path)

    def process_path(self, path: Path) -> dict:
        approval_id = path.stem
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ApprovalTransportError("approval file is too large")
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ApprovalTransportError(
                    "approval must be a JSON object"
                )
            approval = ApprovalRequest.from_dict(raw)
            if approval.id != path.stem:
                raise ApprovalTransportError(
                    "approval id must match the request filename"
                )
            approval_id = approval.id
            authorization_id = self.approve(
                approval.task_id,
                approval.id,
            )
            response = {
                "id": approval.id,
                "task_id": approval.task_id,
                "status": "APPROVED",
                "authorization_id": authorization_id,
                "processed_at": time.time(),
            }
        except Exception as exc:
            if not APPROVAL_ID.fullmatch(approval_id):
                approval_id = "invalid-approval"
            response = {
                "id": approval_id,
                "status": "ERROR",
                "error": f"{type(exc).__name__}: {exc}",
                "processed_at": time.time(),
            }
        self._atomic(
            self.responses / f"{approval_id}.json",
            response,
        )
        try:
            os.replace(path, self.processed / path.name)
        except FileNotFoundError:
            pass
        return response

    def process_pending(self) -> int:
        count = 0
        for path in sorted(self.inbox.glob("*.json")):
            self.process_path(path)
            count += 1
        return count
