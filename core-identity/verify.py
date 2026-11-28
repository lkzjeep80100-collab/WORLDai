from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import os
import sys

ROOT = Path(__file__).resolve().parent
CANONICAL = ROOT / "canonical"
REPO_ROOT = ROOT.parent
BASELINE = ROOT / "canonical.sha256"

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


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_baseline(baseline_path):
    baseline = {}
    if baseline_path is None or not baseline_path.is_file():
        return baseline
    for line in baseline_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, _, name = line.partition("  ")
        if name:
            baseline[name.strip()] = digest
    return baseline


def resolve_manifest_entry(entry, canonical_dir=None, repo_root=None):
    """Resolve a manifest entry to a path.

    Bare names refer to the identity snapshot in canonical/. Entries with a
    directory part refer to repository-root-relative source files. Returns
    None for unsafe paths (absolute, or escaping the repository root).
    """
    canonical_dir = canonical_dir or CANONICAL
    repo_root = (repo_root or REPO_ROOT).resolve()
    posix = PurePosixPath(entry)
    if posix.is_absolute() or ".." in posix.parts:
        return None
    if "/" in entry:
        resolved = (repo_root / posix).resolve()
    else:
        resolved = (Path(canonical_dir) / posix).resolve()
    try:
        resolved.relative_to(repo_root)
    except ValueError:
        return None
    return resolved


def check_identity(canonical_dir, baseline_path=None, repo_root=None):
    """Integrity check of the canonical identity directory.

    Returns (ok, lines, current_hashes). Failure covers: missing required
    files, invalid manifest JSON, and hash mismatches against the baseline
    when one exists. Canonical files listed in the manifest but absent from
    disk are reported as warnings only.
    """
    lines = []
    failed = False
    hashes = {}

    lines.append("CORE Identity Integrity Check")
    lines.append("=" * 32)

    baseline = load_baseline(baseline_path)

    for name in required:
        path = canonical_dir / name

        if not path.is_file():
            lines.append(f"MISSING  {name}")
            failed = True
            continue

        digest = sha256_file(path)
        hashes[name] = digest

        if name in baseline and baseline[name] != digest:
            lines.append(f"TAMPERED {name}  {digest[:12]}")
            failed = True
        else:
            lines.append(f"OK       {name}  {digest[:12]}")

    manifest_path = canonical_dir / "CORE_MANIFEST.json"

    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            lines.append("")
            lines.append("Entity : " + str(manifest.get("entity", "UNKNOWN")))
            lines.append("System : " + str(manifest.get("system", "UNKNOWN")))
            lines.append("Status : " + str(manifest.get("status", "UNKNOWN")))

            listed = manifest.get("files", [])
            for name in listed:
                resolved = resolve_manifest_entry(name, canonical_dir, repo_root)
                if resolved is None:
                    lines.append(f"UNSAFE   manifest path escapes repository: {name}")
                    failed = True
                elif not resolved.is_file():
                    lines.append(f"WARNING  listed in manifest but absent: {name}")
        except Exception as exc:
            lines.append(f"INVALID MANIFEST: {exc}")
            failed = True

    lines.append("")
    if failed:
        lines.append("CORE IDENTITY: FAILED")
    elif not baseline:
        lines.append("CORE IDENTITY: PRESENT (no baseline, tamper detection inactive)")
    else:
        lines.append("CORE IDENTITY: PRESENT")
        lines.append("NOTE: the baseline detects accidental corruption, not a")
        lines.append("determined attacker who can rewrite it together with the files.")
        lines.append("A hardware-backed root of trust (Android Keystore) is the planned")
        lines.append("evolution for a real trust anchor.")

    return (not failed), lines, hashes


def write_baseline(baseline_path, canonical_dir, hashes):
    rows = [f"{digest}  {name}" for name, digest in sorted(hashes.items())]
    baseline_path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="CORE identity integrity check")
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="record current canonical hashes into canonical.sha256",
    )
    args = parser.parse_args(argv)

    if args.update_baseline:
        ok, lines, hashes = check_identity(CANONICAL, None)
        if not ok:
            print("\n".join(lines))
            print("REFUSING to write a baseline from a failed state")
            return 1
        write_baseline(BASELINE, CANONICAL, hashes)
        print(f"Baseline written: {BASELINE} ({len(hashes)} files)")
        return 0

    ok, lines, _ = check_identity(CANONICAL, BASELINE)
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
