#!/data/data/com.termux/files/usr/bin/python
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core-android" / "src"))

from native_client import NativeAccessibilityClient


def main() -> int:
    client = NativeAccessibilityClient(
        token_path=ROOT / "core-android" / "state" / "native-token"
    )
    status = client.status()
    if not status.get("ready"):
        raise SystemExit("CORE Android native service is not ready")

    code = input("Code d'association CORE Android (6 chiffres): ").strip()
    client.pair(code)
    package = client.current_package()
    print("CORE Android native bridge: PAIRED")
    print(f"Foreground package: {package}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
