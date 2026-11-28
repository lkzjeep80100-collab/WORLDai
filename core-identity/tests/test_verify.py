from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from verify import check_identity, load_baseline, write_baseline


def make_canonical(tmp):
    canonical = tmp / "canonical"
    canonical.mkdir(parents=True)
    (canonical / "01_CORE_IDENTITY.md").write_text("identity\n", encoding="utf-8")
    (canonical / "02_CORE_PERSONALITY.md").write_text("personality\n", encoding="utf-8")
    (canonical / "03_CORE_MISSION.md").write_text("mission\n", encoding="utf-8")
    (canonical / "04_CORE_AUTONOMY_PERMISSIONS.md").write_text("autonomy\n", encoding="utf-8")
    (canonical / "09_CORE_VISUAL_IDENTITY.md").write_text("visual\n", encoding="utf-8")
    (canonical / "10_CORE_HISTORY.md").write_text("history\n", encoding="utf-8")
    (canonical / "11_CORE_UNKNOWNS.md").write_text("unknowns\n", encoding="utf-8")
    (canonical / "13_CORE_MASTER_PROMPT.md").write_text("master prompt\n", encoding="utf-8")
    (canonical / "CORE_MANIFEST.json").write_text(
        json.dumps({"entity": "CORE", "system": "WorldAI", "files": []}),
        encoding="utf-8",
    )
    return canonical


failures = []


def check(name, condition, detail=""):
    if condition:
        print(f"PASS  {name}")
    else:
        print(f"FAIL  {name} {detail}")
        failures.append(name)


with __import__("tempfile").TemporaryDirectory() as tmp:
    tmp = Path(tmp)

    ok, lines, hashes = check_identity(make_canonical(tmp / "case1"))
    check("all present passes", ok is True)
    check("hashes cover every required file", set(hashes) == {
        "01_CORE_IDENTITY.md",
        "02_CORE_PERSONALITY.md",
        "03_CORE_MISSION.md",
        "04_CORE_AUTONOMY_PERMISSIONS.md",
        "09_CORE_VISUAL_IDENTITY.md",
        "10_CORE_HISTORY.md",
        "11_CORE_UNKNOWNS.md",
        "13_CORE_MASTER_PROMPT.md",
        "CORE_MANIFEST.json",
    })
    check("absent baseline is reported", "no baseline" in "\n".join(lines))

with __import__("tempfile").TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    canonical = make_canonical(tmp / "case2")
    (canonical / "01_CORE_IDENTITY.md").unlink()

    ok, lines, _ = check_identity(canonical)
    check("missing required file fails", ok is False)
    check("missing file is named", any(l.startswith("MISSING") and "01_CORE_IDENTITY.md" in l for l in lines))

with __import__("tempfile").TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    canonical = make_canonical(tmp / "case3")
    baseline_path = tmp / "canonical.sha256"
    _, _, hashes = check_identity(canonical)
    write_baseline(baseline_path, canonical, hashes)
    check("baseline written with 9 entries", len(load_baseline(baseline_path)) == 9)

    (canonical / "02_CORE_PERSONALITY.md").write_text("TAMPERED\n", encoding="utf-8")
    ok, lines, _ = check_identity(canonical, baseline_path)
    check("tampered content fails", ok is False)
    check("tampered file is named", any(l.startswith("TAMPERED") and "02_CORE_PERSONALITY.md" in l for l in lines))

with __import__("tempfile").TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    canonical = make_canonical(tmp / "case4")
    (canonical / "CORE_MANIFEST.json").write_text("{not json", encoding="utf-8")

    ok, lines, _ = check_identity(canonical)
    check("invalid manifest fails", ok is False)
    check("invalid manifest is reported", any("INVALID MANIFEST" in l for l in lines))

with __import__("tempfile").TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    canonical = make_canonical(tmp / "case5")
    manifest = json.loads((canonical / "CORE_MANIFEST.json").read_text(encoding="utf-8"))
    manifest["files"] = ["05_CORE_ARCHITECTURE.md", "06_CORE_MEMORY.md"]
    (canonical / "CORE_MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")

    ok, lines, _ = check_identity(canonical, repo_root=tmp)
    check("manifest-listed absent files are warnings, not failures", ok is True)
    check("absent listed files are named", any("05_CORE_ARCHITECTURE.md" in l and l.startswith("WARNING") for l in lines))

with __import__("tempfile").TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    canonical = make_canonical(tmp / "case6")
    baseline_path = tmp / "canonical.sha256"
    _, _, hashes = check_identity(canonical)
    write_baseline(baseline_path, canonical, hashes)

    ok, lines, _ = check_identity(canonical, baseline_path)
    check("untouched identity passes with baseline", ok is True)
    check("baseline status reported", "PRESENT" in "\n".join(lines))

print()
if failures:
    print(f"CORE IDENTITY TESTS: {len(failures)} FAILED")
    sys.exit(1)
print("CORE IDENTITY: ALL TESTS PASSED")

from verify import resolve_manifest_entry

with __import__("tempfile").TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    repo = tmp / "repo"
    canonical = make_canonical(repo / "core-identity")
    spec = repo / "docs" / "canonical-spec"
    spec.mkdir(parents=True)
    (spec / "08_CORE_SECURITY.md").write_text("security\n", encoding="utf-8")

    resolved = resolve_manifest_entry("docs/canonical-spec/08_CORE_SECURITY.md",
                                      canonical, repo)
    check("manifest path with directory resolves from repo root",
          resolved is not None and resolved.is_file(),
          detail=str(resolved))

    bare = resolve_manifest_entry("01_CORE_IDENTITY.md", canonical, repo)
    check("bare manifest name resolves inside snapshot",
          bare is not None and bare.is_file(), detail=str(bare))

    check("parent escape is rejected",
          resolve_manifest_entry("../outside.md", canonical, repo) is None)

    check("absolute path is rejected",
          resolve_manifest_entry(str(tmp / "evil.md"), canonical, repo) is None)

    deep = resolve_manifest_entry("docs/../../evil.md", canonical, repo)
    check("nested traversal is rejected", deep is None)

    manifest = json.loads((canonical / "CORE_MANIFEST.json").read_text(encoding="utf-8"))
    manifest["files"] = ["docs/canonical-spec/08_CORE_SECURITY.md", "01_CORE_IDENTITY.md"]
    (canonical / "CORE_MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    ok, lines, _ = check_identity(canonical, repo_root=repo)
    check("repo-root manifest entries verified without warning", ok is True
          and not any(l.startswith("WARNING") for l in lines),
          detail="\n".join(l for l in lines if "WARNING" in l or "UNSAFE" in l))

    manifest["files"] = ["../escape.md"]
    (canonical / "CORE_MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    ok, lines, _ = check_identity(canonical, repo_root=repo)
    check("escaping manifest entry fails the check", ok is False
          and any(l.startswith("UNSAFE") for l in lines))
