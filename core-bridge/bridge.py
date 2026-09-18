#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[1]
for path in (
    ROOT / "core-android" / "src",
    ROOT / "core-bridge" / "src",
    ROOT / "core-orchestrator" / "src",
    ROOT / "core-router" / "src",
    ROOT / "core-tools" / "src",
    ROOT / "core-permissions" / "src",
    ROOT / "core-runtime" / "src",
    ROOT / "core-memory" / "src",
    ROOT / "core-memory" / "adapters",
):
    sys.path.insert(0, str(path))

from auth import open_or_create_token
from bootstrap import build_components
from server import make_server
from service import BridgeService


def main() -> int:
    parser = argparse.ArgumentParser(description="CORE Bridge v0.1 local HTTP transport")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--actor", default="external:chatgpt")
    args = parser.parse_args()

    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        print(
            "Refusing non-loopback bind in v0.1. Use a separate authenticated/tunneled transport later.",
            file=sys.stderr,
        )
        return 2

    token_path = ROOT / "core-bridge" / "state" / "bridge.token"
    token = open_or_create_token(token_path)
    components = build_components(ROOT)
    service = BridgeService(components, actor=args.actor)
    server = make_server(args.host, args.port, service=service, token=token)

    print(f"CORE Bridge v0.1 listening on http://{args.host}:{args.port}")
    print(f"Actor: {args.actor}")
    print(f"Token file: {token_path}")
    print("Loopback only. Token value is intentionally not printed.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        components.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
