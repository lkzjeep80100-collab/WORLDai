from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable
import json
import os
import re
import time


MISSION_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_MISSION_CHARS = 4000
MAX_FILE_BYTES = 32 * 1024


class MissionTransportError(RuntimeError):
    pass


@dataclass(frozen=True)
class MissionRequest:
    id: str
    goal: str

    @classmethod
    def from_dict(cls, raw: dict) -> "MissionRequest":
        unknown = set(raw) - {"id", "goal"}
        if unknown:
            raise MissionTransportError(
                f"unsupported mission fields: {sorted(unknown)}"
            )
        mission_id = raw.get("id")
        goal = raw.get("goal")
        if not isinstance(mission_id, str) or not MISSION_ID.fullmatch(mission_id):
            raise MissionTransportError("invalid mission id")
        if not isinstance(goal, str) or not goal.strip():
            raise MissionTransportError("goal must be a non-empty string")
        if len(goal) > MAX_MISSION_CHARS:
            raise MissionTransportError("goal is too long")
        return cls(id=mission_id, goal=goal.strip())


class MissionFileTransport:
    """
    Narrow mission ingress for CORE Runtime v0.2.

    A mission can supply only an id and natural-language goal. It cannot
    nominate a tool, risk level, permission scope, actor, shell command or
    authorization. Planning and permissions stay inside CORE.
    """

    def __init__(
        self,
        state_dir: str | Path,
        *,
        submit: Callable[[str, str], str],
    ) -> None:
        self.root = Path(state_dir) / "missions"
        self.inbox = self.root / "inbox"
        self.responses = self.root / "responses"
        self.processed = self.root / "processed"
        for path in (self.inbox, self.responses, self.processed):
            path.mkdir(parents=True, exist_ok=True)
        self.submit = submit

    @staticmethod
    def _atomic(path: Path, payload: dict) -> None:
        temp = path.with_suffix(".tmp")
        temp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temp, path)

    def process_path(self, path: Path) -> dict:
        mission_id = path.stem
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                raise MissionTransportError("mission file is too large")
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise MissionTransportError("mission must be a JSON object")
            mission = MissionRequest.from_dict(raw)
            if mission.id != path.stem:
                raise MissionTransportError(
                    "mission id must match the request filename"
                )
            mission_id = mission.id
            task_id = self.submit(mission.goal, mission.id)
            response = {
                "id": mission.id,
                "status": "ACCEPTED",
                "task_id": task_id,
                "accepted_at": time.time(),
            }
        except Exception as exc:
            if not MISSION_ID.fullmatch(mission_id):
                mission_id = "invalid-mission"
            response = {
                "id": mission_id,
                "status": "ERROR",
                "error": f"{type(exc).__name__}: {exc}",
                "processed_at": time.time(),
            }

        self._atomic(self.responses / f"{mission_id}.json", response)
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
