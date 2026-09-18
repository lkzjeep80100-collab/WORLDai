from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
import json
import os
import re
import time


ALLOWED_ANDROID_TOOLS = frozenset({
    "android.foreground.package",
    "android.screen.observe",
    "android.ui.inspect",
    "android.app.open",
    "android.ui.action",
})

_REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class TransportError(RuntimeError):
    pass


@dataclass(frozen=True)
class FileRequest:
    id: str
    tool: str
    arguments: dict[str, Any]

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "FileRequest":
        request_id = raw.get("id")
        tool = raw.get("tool")
        arguments = raw.get("arguments", {})
        if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
            raise TransportError("invalid request id")
        if tool not in ALLOWED_ANDROID_TOOLS:
            raise TransportError("tool is not allowed on Android file transport")
        if not isinstance(arguments, dict):
            raise TransportError("arguments must be an object")
        unknown = set(raw) - {"id", "tool", "arguments"}
        if unknown:
            raise TransportError(
                f"unsupported request fields: {sorted(unknown)}"
            )
        return cls(
            id=request_id,
            tool=tool,
            arguments=dict(arguments),
        )


class AndroidFileTransport:
    """
    File-based transport crossing the Android app sandbox.

    Remote Desktop may write a request file; a Termux-owned worker consumes
    it and invokes only the explicitly allowlisted CORE Android tools.
    """

    def __init__(
        self,
        state_dir: str | Path,
        *,
        execute: Callable[[str, dict[str, Any]], dict[str, Any]],
    ) -> None:
        self.state_dir = Path(state_dir)
        self.inbox = self.state_dir / "inbox"
        self.responses = self.state_dir / "responses"
        self.processed = self.state_dir / "processed"
        for path in (self.inbox, self.responses, self.processed):
            path.mkdir(parents=True, exist_ok=True)
        self.execute = execute

    def _response_path(self, request_id: str) -> Path:
        return self.responses / f"{request_id}.json"

    @staticmethod
    def _write_atomic(path: Path, payload: dict[str, Any]) -> None:
        temp = path.with_suffix(".tmp")
        temp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temp, path)

    def process_path(self, path: Path) -> dict[str, Any]:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise TransportError("request must be a JSON object")
            request = FileRequest.from_dict(raw)

            existing = self._response_path(request.id)
            if existing.exists():
                response = json.loads(
                    existing.read_text(encoding="utf-8")
                )
            else:
                result = self.execute(
                    request.tool,
                    request.arguments,
                )
                response = {
                    "id": request.id,
                    "status": "OK",
                    "tool": request.tool,
                    "result": result,
                    "processed_at": time.time(),
                }
                self._write_atomic(existing, response)

        except Exception as exc:
            request_id = path.stem
            if not _REQUEST_ID.fullmatch(request_id):
                request_id = "invalid-request"
            response = {
                "id": request_id,
                "status": "ERROR",
                "error": f"{type(exc).__name__}: {exc}",
                "processed_at": time.time(),
            }
            self._write_atomic(
                self._response_path(request_id),
                response,
            )

        destination = self.processed / path.name
        try:
            os.replace(path, destination)
        except FileNotFoundError:
            pass
        return response

    def process_pending(self) -> int:
        count = 0
        for path in sorted(self.inbox.glob("*.json")):
            self.process_path(path)
            count += 1
        return count
