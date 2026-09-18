from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
import re
import shutil
import subprocess


class ADBError(RuntimeError):
    pass


@dataclass(frozen=True)
class CommandResult:
    stdout: bytes
    stderr: bytes
    returncode: int


class Runner(Protocol):
    def __call__(
        self,
        argv: list[str],
        timeout: int = 15,
    ) -> CommandResult:
        ...


def subprocess_runner(
    argv: list[str],
    timeout: int = 15,
) -> CommandResult:
    completed = subprocess.run(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )
    return CommandResult(
        stdout=completed.stdout,
        stderr=completed.stderr,
        returncode=completed.returncode,
    )


def default_adb_path() -> str:
    discovered = shutil.which("adb")
    if discovered:
        return discovered
    termux = Path("/data/data/com.termux/files/usr/bin/adb")
    if termux.exists():
        return str(termux)
    return "adb"


class ADBClient:
    def __init__(
        self,
        *,
        adb_path: str | None = None,
        serial: str | None = None,
        runner: Runner = subprocess_runner,
    ) -> None:
        self.adb_path = adb_path or default_adb_path()
        self.serial = serial
        self.runner = runner

    def _argv(self, *args: str) -> list[str]:
        argv = [self.adb_path]
        if self.serial:
            argv += ["-s", self.serial]
        argv.extend(args)
        return argv

    def _run(
        self,
        *args: str,
        timeout: int = 15,
    ) -> bytes:
        result = self.runner(self._argv(*args), timeout)
        if result.returncode != 0:
            detail = (
                result.stderr.decode("utf-8", errors="replace").strip()
                or result.stdout.decode(
                    "utf-8",
                    errors="replace",
                ).strip()
                or f"exit={result.returncode}"
            )
            raise ADBError(detail)
        return result.stdout

    def devices(self) -> list[str]:
        raw = self._run("devices").decode(
            "utf-8",
            errors="replace",
        )
        devices: list[str] = []
        for line in raw.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                devices.append(parts[0])
        return devices

    def _try_mdns_connect(self) -> None:
        if self.serial:
            return
        try:
            raw = self._run("mdns", "services", timeout=8).decode(
                "utf-8",
                errors="replace",
            )
        except Exception:
            return

        endpoints: list[str] = []
        for line in raw.splitlines():
            if "_adb-tls-connect._tcp" not in line:
                continue
            match = re.search(
                r"(\d{1,3}(?:\.\d{1,3}){3}:\d+)",
                line,
            )
            if match:
                endpoints.append(match.group(1))

        for endpoint in dict.fromkeys(endpoints):
            try:
                self._run("connect", endpoint, timeout=10)
            except Exception:
                continue

    def require_device(self) -> str:
        devices = self.devices()
        if self.serial:
            if self.serial not in devices:
                raise ADBError(
                    f"ADB device not available: {self.serial}"
                )
            return self.serial
        if not devices:
            self._try_mdns_connect()
            devices = self.devices()
        if not devices:
            raise ADBError(
                "No authorized ADB device. Enable Wireless debugging; "
                "if this phone has not been paired before, pair it once."
            )
        if len(devices) > 1:
            raise ADBError(
                "Multiple ADB devices detected; set an explicit serial."
            )
        return devices[0]

    def shell(
        self,
        *args: str,
        timeout: int = 15,
    ) -> str:
        self.require_device()
        return self._run(
            "shell",
            *args,
            timeout=timeout,
        ).decode("utf-8", errors="replace")

    def exec_out(
        self,
        *args: str,
        timeout: int = 15,
    ) -> bytes:
        self.require_device()
        return self._run(
            "exec-out",
            *args,
            timeout=timeout,
        )

    def current_package(self) -> str | None:
        probes = (
            ("dumpsys", "activity", "activities"),
            ("dumpsys", "window", "windows"),
        )
        patterns = (
            r"mResumedActivity:.*? ([A-Za-z0-9._]+)/",
            r"mCurrentFocus=.*? ([A-Za-z0-9._]+)/",
            r"mFocusedApp=.*? ([A-Za-z0-9._]+)/",
        )
        for probe in probes:
            text = self.shell(*probe, timeout=20)
            for pattern in patterns:
                match = re.search(pattern, text)
                if match:
                    return match.group(1)
        return None

    def capture_png(self) -> bytes:
        return self.exec_out("screencap", "-p", timeout=20)

    def capture_to(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = self.capture_png()
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ADBError("screencap did not return a PNG")
        target.write_bytes(raw)
        return target

    def dump_ui_xml(self) -> str:
        remote = "/sdcard/core-window.xml"
        self.shell("uiautomator", "dump", remote, timeout=30)
        try:
            raw = self.exec_out("cat", remote, timeout=15)
        finally:
            try:
                self.shell("rm", "-f", remote)
            except ADBError:
                pass
        text = raw.decode("utf-8", errors="replace").strip()
        if "<hierarchy" not in text:
            raise ADBError("uiautomator did not return a hierarchy")
        return text

    @staticmethod
    def _require_int(value: int, name: str) -> int:
        if not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} must be a non-negative integer")
        return value

    def tap(
        self,
        x: int,
        y: int,
        *,
        expected_package: str | None = None,
    ) -> None:
        self.shell(
            "input",
            "tap",
            str(self._require_int(x, "x")),
            str(self._require_int(y, "y")),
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
        values = [
            self._require_int(x1, "x1"),
            self._require_int(y1, "y1"),
            self._require_int(x2, "x2"),
            self._require_int(y2, "y2"),
            self._require_int(duration_ms, "duration_ms"),
        ]
        self.shell("input", "swipe", *(str(v) for v in values))

    def text(
        self,
        value: str,
        *,
        expected_package: str | None = None,
    ) -> None:
        if not isinstance(value, str) or not value:
            raise ValueError("text must be a non-empty string")
        if any(ord(ch) < 32 for ch in value):
            raise ValueError("control characters are not supported")
        if not re.fullmatch(r"[A-Za-z0-9 _.,:@/+\-=?%]+", value):
            raise ValueError(
                "v0.1 text input supports a conservative ASCII subset"
            )
        encoded = value.replace("%", "%25").replace(" ", "%s")
        self.shell("input", "text", encoded)

    def keyevent(self, keycode: str) -> None:
        if not re.fullmatch(r"[A-Z0-9_]+", keycode):
            raise ValueError("invalid Android keycode")
        self.shell("input", "keyevent", keycode)

    def back(
        self,
        *,
        expected_package: str | None = None,
    ) -> None:
        self.keyevent("KEYCODE_BACK")

    def home(self) -> None:
        self.keyevent("KEYCODE_HOME")

    def open_settings(self) -> None:
        self.shell(
            "am",
            "start",
            "-a",
            "android.settings.SETTINGS",
            timeout=20,
        )

    def launch_package(self, package: str) -> None:
        if not re.fullmatch(r"[A-Za-z0-9._]+", package):
            raise ValueError("invalid Android package name")
        self.shell(
            "monkey",
            "-p",
            package,
            "-c",
            "android.intent.category.LAUNCHER",
            "1",
            timeout=20,
        )
