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
- Optionally (CORE_ACP_APPROVALS=1 or --approvals), a PERMISSION_REQUIRED
  outcome triggers an ACP session/request_permission round trip. A client
  selection is only a choice relay: it maps to a short-expiry signed
  founder grant installed through the same trust model as the
  founder-chat-approval prototype (risk 2-3, no irreversible actions).
"""
from __future__ import annotations

from pathlib import Path
import argparse
import json
import os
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
        reader: Callable[[], dict[str, Any] | None] | None = None,
        approver: Any = None,
    ) -> None:
        self.service = service
        self._writer = writer or self._stdout_writer
        self._reader = reader
        self._approver = approver
        self.sessions: dict[str, dict[str, Any]] = {}
        self._next_session = 1
        self._request_seq = 0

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
        stop_reason: StopReason = "end_turn"
        if (
            outcome.get("status") == "PERMISSION_REQUIRED"
            and self._approver is not None
        ):
            outcome, stop_reason = self._permission_round_trip(
                session_id, text, outcome
            )
        rendered = self._render(outcome)
        self.notify_update(
            session_id,
            {
                "sessionUpdate": "agent_message_chunk",
                "contentBlock": {"type": "text", "text": rendered},
            },
        )
        if stop_reason != "end_turn":
            return {"stopReason": stop_reason}
        if outcome.get("status") == "DENIED":
            return {"stopReason": "refusal"}
        return {"stopReason": "end_turn"}

    def _permission_round_trip(
        self,
        session_id: str,
        text: str,
        outcome: dict[str, Any],
    ) -> tuple[dict[str, Any], StopReason]:
        self._request_seq += 1
        request_id = self._request_seq
        self.send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "session/request_permission",
                "params": {
                    "sessionId": session_id,
                    "options": [
                        {
                            "id": "allow_once",
                            "name": "Allow once",
                            "kind": "allow_once",
                        },
                        {
                            "id": "reject_once",
                            "name": "Reject once",
                            "kind": "reject_once",
                        },
                    ],
                    "toolCall": {
                        "toolCallId": str(outcome.get("route_id") or ""),
                        "kind": "tool_call",
                    },
                },
            }
        )
        response = self._await_client_response(request_id)
        selection = (response.get("result") or {}).get("outcome") or {}
        if not (
            selection.get("outcome") == "selected"
            and selection.get("optionId") == "allow_once"
        ):
            declined = {
                **outcome,
                "status": "DENIED",
                "message": "permission declined by client",
            }
            return declined, "refusal"
        try:
            self._approver.approve_once(
                outcome.get("tool"),
                dict(outcome.get("arguments") or {}),
                actor=getattr(self.service, "actor", "external:acp"),
            )
        except (PermissionError, ValueError, RuntimeError) as exc:
            refused = {
                **outcome,
                "status": "DENIED",
                "message": f"approval refused: {exc}",
            }
            return refused, "refusal"
        return self.service.message(text), "end_turn"

    def _await_client_response(
        self,
        request_id: Any,
    ) -> dict[str, Any]:
        cancelled: dict[str, Any] = {
            "result": {"outcome": {"outcome": "cancelled"}}
        }
        if self._reader is None:
            return cancelled
        while True:
            message = self._reader()
            if message is None:
                return cancelled
            if not isinstance(message, dict):
                continue
            if message.get("id") == request_id and (
                "result" in message or "error" in message
            ):
                return message
            if message.get("method") is not None:
                self.handle(message)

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
        if outcome.get("message"):
            lines.append(outcome["message"])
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
        description="CORE ACP adapter v0.2 (stdio, NDJSON JSON-RPC)"
    )
    parser.add_argument("--root", default=".")
    parser.add_argument("--actor", default="external:acp")
    parser.add_argument(
        "--approvals",
        action="store_true",
        help=(
            "enable interactive session/request_permission round trips "
            "(also CORE_ACP_APPROVALS=1)"
        ),
    )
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

    env_flag = os.environ.get("CORE_ACP_APPROVALS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    approver = None
    if args.approvals or env_flag:
        from approval import FounderApproval

        approver = FounderApproval(components)

    stdin_lines = iter(sys.stdin)

    def read_message() -> dict[str, Any] | None:
        for line in stdin_lines:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
        return None

    agent = AcpAgent(service, reader=read_message, approver=approver)

    try:
        for line in stdin_lines:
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
