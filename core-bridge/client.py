#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import argparse
import json
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
TOKEN_PATH = ROOT / "core-bridge" / "state" / "bridge.token"


def request(method: str, path: str, *, body=None, base="http://127.0.0.1:8765"):
    token = TOKEN_PATH.read_text(encoding="ascii").strip()
    data = None
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Local test client for CORE Bridge")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("health")
    sub.add_parser("tools")
    msg = sub.add_parser("message")
    msg.add_argument("text")
    tool = sub.add_parser("tool")
    tool.add_argument("name")
    tool.add_argument("arguments", nargs="?", default="{}", help="JSON object")
    args = parser.parse_args()

    try:
        if args.cmd == "health":
            result = request("GET", "/v1/health")
        elif args.cmd == "tools":
            result = request("GET", "/v1/tools")
        elif args.cmd == "message":
            result = request("POST", "/v1/message", body={"message": args.text})
        else:
            parsed = json.loads(args.arguments)
            if not isinstance(parsed, dict):
                raise ValueError("arguments JSON must be an object")
            result = request("POST", "/v1/tool", body={"tool": args.name, "arguments": parsed})
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, urllib.error.URLError, ValueError, json.JSONDecodeError) as exc:
        print(f"CORE Bridge client error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
