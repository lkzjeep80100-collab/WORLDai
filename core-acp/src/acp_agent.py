#!/usr/bin/env python3
"""CORE ACP adapter v0.1.

Exposes CORE as an Agent Client Protocol (ACP) agent over newline-delimited
JSON-RPC on stdio, so ACP clients such as hermes.nvim can talk to CORE.

Contract:

- The adapter is a plain BridgeService client. It holds no privilege and
  cannot bypass the permission engine.
- Only registered tools are reachable, exactly as through the CORE Bridge.
- A PERMISSION_REQUIRED or DENIED outcome is reported honestly to the
  client; it is never auto-approved by the adapter.
"""
from __future__ import annotations

from pathlib import Path
import argparse
import json
import sys
from typing import Any, Callable

PROTOCOL_VERSION = 1

StopReason = str


class AcpAgent:
    """ACP agent surface over a CORE BridgeService."""

    def __init__(
        self,
        service: Any,
        *,
        writer: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.service = service
        self._writer = writer or self._stdout_writer
        self.sessions: dict[str, dict[str, Any]] = {}
        self._next_session = 1

    @staticmethod
    def _stdout_writer(message: dict[str, Any]) -> None:
        sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    def send(self, message: dict[str, Any]) -> None:
        self._writer(message)

    def notify_update(
        self,
        session_id: str,
        update: dict[str, Any],
    ) -> None:
        self.send(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {"sessionId": session_id, "update": update},
            }
        )

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": code, "message": message},
        }

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        method = message.get("method")
        params = message.get("params") or {}
        request_id = message.get("id")

        if method is None:
            return None

        try:
            if method == "initialize":
                result = self._initialize(params)
            elif method == "session/new":
                result = self._session_new(params)
            elif method == "session/prompt":
                result = self._session_prompt(params)
            elif method == "authenticate":
                result = {}
            elif request_id is None:
                return None
            else:
                return self._error(
                    request_id,
                    -32601,
                    f"method not supported: {method}",
                )
        except ValueError as exc:
            if request_id is None:
                return None
            return self._error(request_id, -32602, str(exc))

        if request_id is None:
            return None
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "agentCapabilities": {
                "loadSession": False,
                "promptCapabilities": {
                    "audio": False,
                    "embeddedContext": True,
                    "image": False,
                },
            },
            "authMethods": [],
        }

    def _session_new(self, params: dict[str, Any]) -> dict[str, Any]:
        session_id = f"core-{self._next_session}"
        self._next_session += 1
        self.sessions[session_id] = {
            "cwd": params.get("cwd") or ".",
        }
        return {
            "sessionId": session_id,
            "modes": {
                "current": "core",
                "available": [
                    {
                        "id": "core",
                        "name": "CORE",
                        "description": (
                            "WORLDai CORE governed loop "
                            "(permission engine enforced)"
                        ),
                    }
                ],
            },
        }

    def _session_prompt(self, params: dict[str, Any]) -> dict[str, Any]:
        session_id = params.get("sessionId")
        if session_id not in self.sessions:
            raise ValueError(f"unknown session: {session_id!r}")
        text = self._prompt_text(params.get("prompt") or [])
        outcome = self.service.message(text)
        rendered = self._render(outcome)
        self.notify_update(
            session_id,
            {
                "sessionUpdate": "agent_message_chunk",
                "contentBlock": {"type": "text", "text": rendered},
            },
        )
        status = outcome.get("status")
        if status == "DENIED":
            stop_reason: StopReason = "refusal"
        elif status == "UNSUPPORTED":
            stop_reason = "end_turn"
        else:
            stop_reason = "end_turn"
        return {"stopReason": stop_reason}

    @staticmethod
    def _prompt_text(blocks: list[Any]) -> str:
        texts = [
            block.get("text", "")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        text = "\n".join(part for part in texts if part)
        if not text.strip():
            raise ValueError("prompt must contain at least one text block")
        return text

    @staticmethod
    def _render(outcome: dict[str, Any]) -> str:
        lines = [f"CORE {outcome.get('status', 'UNKNOWN')}"]
        for key in ("intent", "tool"):
            if outcome.get(key):
                lines.append(f"{key}: {outcome[key]}")
        if outcome.get("status") == "PERMISSION_REQUIRED":
            lines.append(
                "A sensitive action needs a signed founder grant before it "
                "can execute; approve it through the CORE permission flow."
            )
        elif outcome.get("status") == "DENIED":
            lines.append("The permission engine denied this action.")
        result = outcome.get("result")
        if result is not None:
            lines.append(json.dumps(result, ensure_ascii=False, default=repr))
        return "\n".join(lines)

    def process_line(self, line: str) -> str | None:
        stripped = line.strip()
        if not stripped:
            return None
        message = json.loads(stripped)
        if not isinstance(message, dict):
            return None
        response = self.handle(message)
        if response is None:
            return None
        return json.dumps(response, ensure_ascii=False)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="CORE ACP adapter v0.1 (stdio, NDJSON JSON-RPC)"
    )
    parser.add_argument("--root", default=".")
    parser.add_argument("--actor", default="external:acp")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    for path in (
        root / "core-android" / "src",
        root / "core-bridge" / "src",
        root / "core-orchestrator" / "src",
        root / "core-router" / "src",
        root / "core-tools" / "src",
        root / "core-permissions" / "src",
        root / "core-runtime" / "src",
        root / "core-memory" / "src",
        root / "core-memory" / "adapters",
    ):
        sys.path.insert(0, str(path))

    from bootstrap import build_components
    from service import BridgeService

    components = build_components(root)
    service = BridgeService(components, actor=args.actor)
    agent = AcpAgent(service)

    try:
        for line in sys.stdin:
            output = agent.process_line(line)
            if output is not None:
                sys.stdout.write(output + "\n")
                sys.stdout.flush()
    except KeyboardInterrupt:
        pass
    finally:
        components.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
