from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
import json

from auth import bearer_matches
from service import BridgeBusyError, BridgeService, BridgeToolRejected


MAX_BODY_BYTES = 1_000_000


class CoreBridgeHTTPServer(HTTPServer):
    def __init__(self, address, handler_cls, *, service: BridgeService, token: str):
        super().__init__(address, handler_cls)
        self.service = service
        self.token = token


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "COREBridge/0.1"

    def log_message(self, format: str, *args) -> None:
        # Avoid default request logging. In particular, never log auth headers.
        return

    def _json(self, status: int, payload: Any) -> None:
        raw = json.dumps(payload, ensure_ascii=False, default=repr).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self) -> bool:
        return bearer_matches(self.headers.get("Authorization"), self.server.token)

    def _require_auth(self) -> bool:
        if self._authorized():
            return True
        self._json(401, {"error": "unauthorized"})
        return False

    def _body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("invalid Content-Length") from exc
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ValueError("request body too large")
        content_type = self.headers.get("Content-Type", "")
        if "application/json" not in content_type:
            raise ValueError("Content-Type must be application/json")
        raw = self.rfile.read(length)
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("JSON body must be an object")
        return value

    def do_GET(self) -> None:
        if not self._require_auth():
            return
        if self.path == "/v1/health":
            self._json(200, self.server.service.health())
            return
        if self.path == "/v1/tools":
            self._json(200, {"tools": self.server.service.tools()})
            return
        self._json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if not self._require_auth():
            return
        try:
            body = self._body()
            if self.path == "/v1/message":
                self._json(200, self.server.service.message(body.get("message", "")))
                return
            if self.path == "/v1/tool":
                tool = body.get("tool")
                arguments = body.get("arguments", {})
                if not isinstance(tool, str) or not tool:
                    raise ValueError("tool must be a non-empty string")
                if not isinstance(arguments, dict):
                    raise ValueError("arguments must be an object")
                self._json(200, self.server.service.execute_tool(tool, arguments))
                return
            self._json(404, {"error": "not_found"})
        except BridgeToolRejected as exc:
            self._json(403, {"error": "bridge_policy_rejected", "detail": str(exc)})
        except BridgeBusyError as exc:
            self._json(409, {"error": "core_busy", "detail": str(exc)})
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            self._json(400, {"error": "bad_request", "detail": str(exc)})
        except Exception as exc:
            self._json(500, {"error": "internal_error", "detail": f"{type(exc).__name__}: {exc}"})


def make_server(host: str, port: int, *, service: BridgeService, token: str) -> CoreBridgeHTTPServer:
    return CoreBridgeHTTPServer((host, port), BridgeHandler, service=service, token=token)
