import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from memory_engine import (
    MemoryEngine,
    IdentityProtectionError,
)

memory = MemoryEngine()

record = memory.create_record(
    domain="PROJECTS",
    layer="operational",
    title="WorldAI",
    value="CORE runtime construction",
    source_type="system",
)

assert record.domain == "PROJECTS"
assert record.layer == "operational"

print("NORMAL MEMORY: OK")
print("Record:", record.id)

try:
    memory.create_record(
        domain="IDENTITY",
        layer="identity",
        title="Unauthorized identity mutation",
        value="This must not silently modify CORE",
        source_type="external",
    )
except IdentityProtectionError:
    print("IDENTITY PROTECTION: OK")
else:
    raise RuntimeError("Identity protection FAILED")

print("MEMORY ENGINE: PASS")
