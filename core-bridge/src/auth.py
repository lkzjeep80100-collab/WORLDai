from __future__ import annotations

from pathlib import Path
import hmac
import os
import secrets


TOKEN_BYTES = 32


def open_or_create_token(path: str | Path) -> str:
    token_path = Path(path)
    token_path.parent.mkdir(parents=True, exist_ok=True)

    if token_path.exists():
        token = token_path.read_text(encoding="ascii").strip()
        if len(token) < 32:
            raise ValueError("bridge token file is invalid")
    else:
        token = secrets.token_urlsafe(TOKEN_BYTES)
        fd = os.open(token_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, (token + "\n").encode("ascii"))
        finally:
            os.close(fd)

    try:
        os.chmod(token_path, 0o600)
    except OSError:
        pass
    return token


def bearer_matches(header: str | None, expected_token: str) -> bool:
    if not header or not header.startswith("Bearer "):
        return False
    supplied = header[len("Bearer ") :].strip()
    if not supplied:
        return False
    return hmac.compare_digest(supplied, expected_token)
