"""Setup script tests — happy path, idempotency, nvim guard; zero network."""

import os
import pathlib
import shutil
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SETUP = HERE.parent / "setup_hermes_nvim.sh"
BASH = shutil.which("bash")


def run(args, path_env, config_dir):
    return subprocess.run(
        [BASH, str(SETUP), "--config-dir", str(config_dir)] + args,
        env={**os.environ, "PATH": path_env},
        capture_output=True,
        text=True,
    )


with tempfile.TemporaryDirectory() as tmp:
    tmp_path = pathlib.Path(tmp)
    config_dir = tmp_path / "nvim"
    plugins_dir = config_dir / "lua" / "plugins"
    plugins_dir.mkdir(parents=True)
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    stub = stub_dir / "nvim"
    stub.write_text("#!/bin/sh\nexit 0\n")
    stub.chmod(0o755)
    path_env = f"{stub_dir}:{os.environ['PATH']}"

    result = run([], path_env, config_dir)
    assert result.returncode == 0, result.stderr
    spec = plugins_dir / "worldai-core.lua"
    assert spec.exists(), "expected generated lazy spec"
    content = spec.read_text()
    root = SETUP.parent.parent
    assert "Ruddickmg/hermes.nvim" in content
    assert str(root / "core-acp" / "clients" / "hermes.lua") in content
    assert f'root = "{root}"' in content
    assert "auto_connect = true" in content
    print("HAPPY PATH WRITES LAZY SPEC WITH ABSOLUTE GLUE AND ROOT: OK")

    result = run([], path_env, config_dir)
    assert result.returncode == 0, result.stderr
    assert spec.read_text() == content
    print("RERUN IS IDEMPOTENT: OK")

    bare_dir = tmp_path / "bare"
    bare_dir.mkdir()
    for utility in ("cat", "mkdir", "dirname"):
        source = shutil.which(utility)
        assert source, f"coreutil missing: {utility}"
        (bare_dir / utility).symlink_to(source)
    result = run([], str(bare_dir), config_dir)
    assert result.returncode == 1
    assert "nvim not found" in result.stdout + result.stderr
    print("MISSING NVIM FAILS WITH CLEAR ERROR: OK")

    result = run(["--nope"], path_env, config_dir)
    assert result.returncode == 2
    print("UNKNOWN OPTION REJECTED: OK")

print("SETUP HERMES NVIM: ALL TESTS PASSED")
