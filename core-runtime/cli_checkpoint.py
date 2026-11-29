#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core-runtime" / "src"))

from checkpoint import default_checkpoint_path, verify_checkpoint, verify_head_hash, write_checkpoint
from events import EventJournal

DEFAULT_JOURNAL = ROOT / "core-runtime" / "state" / "events.jsonl"
DEFAULT_KEY = ROOT / "core-runtime" / "state" / "journal.checkpoint.key"

USAGE = """Usage:
  python core-runtime/cli_checkpoint.py snapshot [journal_path]
  python core-runtime/cli_checkpoint.py verify [journal_path] [--head-hash <sha256>]
"""


def main(argv: list[str]) -> int:
    head_hash: str | None = None
    if "--head-hash" in argv:
        index = argv.index("--head-hash")
        if index + 1 >= len(argv):
            print("missing value after --head-hash")
            return 2
        head_hash = argv[index + 1]

    args = [item for item in argv[1:] if item not in ("--head-hash", head_hash)]

    if not args:
        print(USAGE)
        return 2

    command = args[0]
    journal_path = Path(args[1]) if len(args) > 1 else DEFAULT_JOURNAL
    journal = EventJournal(journal_path)

    if command == "snapshot":
        checkpoint = write_checkpoint(journal, DEFAULT_KEY)
        print(f"JOURNAL  : {checkpoint.journal}")
        print(f"HEAD     : {checkpoint.head_hash}")
        print(f"RECORDS  : {checkpoint.record_count}")
        print(f"SIGNED BY: {checkpoint.authority_id} at {checkpoint.created_at}")
        print(f"CHECKPOINT FILE: {default_checkpoint_path(journal.path)}")
        print(
            "Anchor this head hash externally (issue comment, notes, git tag) "
            "so tail truncation becomes detectable."
        )
        return 0

    if command == "verify":
        if head_hash is not None:
            try:
                verify_head_hash(journal, head_hash)
            except ValueError as exc:
                print(f"FAIL: {exc}")
                return 1
            print("JOURNAL HEAD: ANCHORED OK")
            return 0
        try:
            checkpoint, new_records = verify_checkpoint(journal, DEFAULT_KEY)
        except (ValueError, OSError) as exc:
            print(f"FAIL: {exc}")
            return 1
        print(f"CHECKPOINT: VALID (signed {checkpoint.created_at})")
        print(f"ANCHORED  : {checkpoint.record_count} records, head {checkpoint.head_hash}")
        print(f"SINCE     : {new_records} new records after the anchor")
        return 0

    print(USAGE)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
