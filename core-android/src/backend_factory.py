from __future__ import annotations

from pathlib import Path
from typing import Any

from adb_client import ADBClient
from native_client import NativeAccessibilityClient


def build_android_backend(project_root: str | Path) -> Any:
    root = Path(project_root).resolve()
    token_path = root / "core-android" / "state" / "native-token"
    native = NativeAccessibilityClient(token_path=token_path)
    if native.is_ready():
        return native
    return ADBClient()
