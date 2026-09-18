from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

sys.path.insert(0, str(SRC))

from memory_engine import (
    MemoryEngine,
    IdentityProtectionError,
)


engine = MemoryEngine()

try:
    engine.create_record(
        domain="IDENTITY",
        layer="identity",
        title="Unauthorized mutation",
        value="CORE identity must not be silently rewritten",
        source_type="external",
    )
except IdentityProtectionError:
    print("IDENTITY WRITE BLOCKED: OK")
else:
    raise RuntimeError(
        "CRITICAL: unauthorized identity write was accepted"
    )

print("IDENTITY GUARD: PASS")
