from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
CANONICAL = ROOT / "canonical"

required = [
    "01_CORE_IDENTITY.md",
    "02_CORE_PERSONALITY.md",
    "03_CORE_MISSION.md",
    "04_CORE_AUTONOMY_PERMISSIONS.md",
    "09_CORE_VISUAL_IDENTITY.md",
    "10_CORE_HISTORY.md",
    "11_CORE_UNKNOWNS.md",
    "13_CORE_MASTER_PROMPT.md",
    "CORE_MANIFEST.json",
]

print("CORE Identity Integrity Check")
print("=" * 32)

failed = False
hashes = {}

for name in required:
    path = CANONICAL / name

    if not path.is_file():
        print(f"MISSING  {name}")
        failed = True
        continue

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    hashes[name] = digest
    print(f"OK       {name}  {digest[:12]}")

manifest_path = CANONICAL / "CORE_MANIFEST.json"

if manifest_path.is_file():
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        print()
        print("Entity :", manifest.get("entity", "UNKNOWN"))
        print("System :", manifest.get("system", "UNKNOWN"))
        print("Status :", manifest.get("status", "UNKNOWN"))
    except Exception as exc:
        print(f"INVALID MANIFEST: {exc}")
        failed = True

print()
if failed:
    print("CORE IDENTITY: FAILED")
    sys.exit(1)

print("CORE IDENTITY: PRESENT")
