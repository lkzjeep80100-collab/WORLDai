from __future__ import annotations

from pathlib import Path
from typing import Any
import base64
import json
import os
import socket


class NativeBridgeError(RuntimeError):
    pass


class NativeAccessibilityClient:
    """Client for CORE's loopback Android AccessibilityService bridge."""

    def __init__(
        self,
        *,
        token_path: str | Path,
        host: str = "127.0.0.1",
        port: int = 8765,
        timeout: float = 7.0,
    ) -> None:
        self.token_path = Path(token_path)
        self.host = host
        self.port = port
        self.timeout = timeout

    def _token(self) -> str:
        if not self.token_path.is_file():
            raise NativeBridgeError("native Android bridge is not paired")
        token = self.token_path.read_text(encoding="utf-8").strip()
        if len(token) < 32:
            raise NativeBridgeError("native Android bridge token is invalid")
        return token
    def _request(
        self,
        op: str,
        *,
        authenticated: bool = True,
        **fields: Any,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"op": op, **fields}
        if authenticated:
            payload["token"] = self._token()

        wire = (
            json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            + "\n"
        ).encode("utf-8")
        chunks: list[bytes] = []
        total = 0

        try:
            with socket.create_connection(
                (self.host, self.port),
                timeout=self.timeout,
            ) as sock:
                sock.settimeout(self.timeout)
                sock.sendall(wire)
                while True:
                    part = sock.recv(65536)
                    if not part:
                        break
                    chunks.append(part)
                    total += len(part)
                    if total > 16 * 1024 * 1024:
                        raise NativeBridgeError("native bridge response too large")
                    if b"\n" in part:
                        break
        except OSError as exc:
            raise NativeBridgeError(f"native bridge unavailable: {exc}") from exc
        raw = b"".join(chunks).split(b"\n", 1)[0]
        if not raw:
            raise NativeBridgeError("native bridge returned no response")
        try:
            response = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise NativeBridgeError("invalid native bridge response") from exc
        if not isinstance(response, dict):
            raise NativeBridgeError("native bridge response is not an object")
        if not response.get("ok"):
            code = response.get("error", "error")
            message = response.get("message", "")
            raise NativeBridgeError(f"{code}: {message}")
        return response

    def status(self) -> dict[str, Any]:
        return self._request("status", authenticated=False)

    def pair(self, code: str) -> None:
        if not code.isdigit() or len(code) != 6:
            raise ValueError("pairing code must contain exactly 6 digits")
        response = self._request(
            "pair",
            authenticated=False,
            code=code,
        )
        token = response.get("token")
        if not isinstance(token, str) or len(token) < 32:
            raise NativeBridgeError("pairing response did not contain a token")
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        self.token_path.write_text(token + "\n", encoding="utf-8")
        os.chmod(self.token_path, 0o600)
    def is_ready(self) -> bool:
        if not self.token_path.is_file():
            return False
        try:
            self.current_package()
            return True
        except NativeBridgeError:
            return False

    def require_device(self) -> str:
        if not self.is_ready():
            raise NativeBridgeError(
                "native AccessibilityService bridge is not ready"
            )
        return "native-accessibility"

    def current_package(self) -> str | None:
        response = self._request("foreground")
        package = response.get("package")
        if package is not None and not isinstance(package, str):
            raise NativeBridgeError("invalid foreground package response")
        return package

    def capture_png(self) -> bytes:
        response = self._request("screenshot")
        encoded = response.get("png_base64")
        if not isinstance(encoded, str):
            raise NativeBridgeError("missing screenshot payload")
        try:
            return base64.b64decode(encoded, validate=True)
        except ValueError as exc:
            raise NativeBridgeError("invalid screenshot payload") from exc

    def dump_ui_xml(self) -> str:
        response = self._request("hierarchy")
        xml = response.get("xml")
        if not isinstance(xml, str):
            raise NativeBridgeError("missing hierarchy payload")
        return xml
    @staticmethod
    def _package(package: str) -> str:
        if not package or len(package) > 160:
            raise ValueError("invalid Android package")
        allowed = set(
            "abcdefghijklmnopqrstuvwxyz"
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            "0123456789_."
        )
        if any(ch not in allowed for ch in package):
            raise ValueError("invalid Android package")
        return package

    def tap(self, x: int, y: int, *, expected_package: str | None = None) -> None:
        if expected_package is None:
            expected_package = self.current_package()
        if not expected_package:
            raise NativeBridgeError("expected foreground package is unavailable")
        self._request(
            "tap",
            expected_package=self._package(expected_package),
            x=int(x),
            y=int(y),
        )

    def swipe(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
        *,
        expected_package: str | None = None,
    ) -> None:
        if expected_package is None:
            expected_package = self.current_package()
        if not expected_package:
            raise NativeBridgeError("expected foreground package is unavailable")
        self._request(
            "swipe",
            expected_package=self._package(expected_package),
            x1=int(x1),
            y1=int(y1),
            x2=int(x2),
            y2=int(y2),
            duration_ms=max(50, min(int(duration_ms), 2000)),
        )

    def text(
        self,
        value: str,
        *,
        expected_package: str | None = None,
    ) -> None:
        if not isinstance(value, str) or len(value) > 2000:
            raise ValueError("text must be a string of at most 2000 characters")
        if expected_package is None:
            expected_package = self.current_package()
        if not expected_package:
            raise NativeBridgeError("expected foreground package is unavailable")
        self._request(
            "text",
            expected_package=self._package(expected_package),
            value=value,
        )

    def back(self, *, expected_package: str | None = None) -> None:
        if expected_package is None:
            expected_package = self.current_package()
        if not expected_package:
            raise NativeBridgeError("expected foreground package is unavailable")
        self._request(
            "back",
            expected_package=self._package(expected_package),
        )
    def home(self) -> None:
        self._request("home")

    def launch_package(self, package: str) -> None:
        self._request("launch", package=self._package(package))

    def open_settings(self) -> None:
        self.launch_package("com.android.settings")
