from pathlib import Path
import stat
import tempfile

from auth import bearer_matches, open_or_create_token

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "bridge.token"
    first = open_or_create_token(path)
    second = open_or_create_token(path)
    assert first == second
    assert len(first) >= 32
    assert bearer_matches(f"Bearer {first}", first)
    assert not bearer_matches("Bearer wrong", first)
    assert not bearer_matches(None, first)
    if hasattr(stat, "S_IMODE"):
        assert stat.S_IMODE(path.stat().st_mode) & 0o077 == 0
    print("PERSISTENT PRIVATE TOKEN: OK")

print("BRIDGE AUTH: PASS")
