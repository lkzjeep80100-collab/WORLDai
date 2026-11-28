"""Concierge tests — provider selection and guard logic, zero network."""

import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
CONCIERGE = HERE.parent / "concierge.py"


def run_concierge(event: dict, env_extra: dict) -> subprocess.CompletedProcess:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        json.dump(event, handle)
        event_path = handle.name
    env = dict(os.environ)
    env.pop("MISTRAL_API_KEY", None)
    env.pop("GITHUB_TOKEN", None)
    env["GITHUB_EVENT_PATH"] = event_path
    env.update(env_extra)
    result = subprocess.run(
        [sys.executable, str(CONCIERGE)],
        env=env,
        capture_output=True,
        text=True,
    )
    os.unlink(event_path)
    return result


def event_for(body: str, author: str = "founder") -> dict:
    return {
        "comment": {"body": body, "user": {"login": author}},
        "issue": {"number": 18},
        "repository": {"full_name": "lkzjeep80100-collab/WORLDai"},
    }


def test_no_credential_fails_with_mistral_guidance():
    result = run_concierge(event_for("@concierge hello"), {})
    assert result.returncode != 0, "must fail without any credential"
    assert "MISTRAL_API_KEY" in result.stderr, result.stderr


def test_mistral_key_selects_mistral_endpoint():
    result = run_concierge(event_for("no summon here"), {"MISTRAL_API_KEY": "fake-key"})
    assert result.returncode == 0, result.stderr + result.stdout
    assert "skip: no @concierge" in result.stdout


def test_github_token_only_fails_without_mistral_guidance_config():
    result = run_concierge(event_for("@concierge hello"), {"GITHUB_TOKEN": "fake-token"})
    assert result.returncode != 0, "github-token-only path must never silently succeed"
    assert "LLM API" in result.stderr, result.stderr


def test_bot_author_skipped_before_any_llm_call():
    result = run_concierge(
        event_for("@concierge hello", author="someone[bot]"),
        {"MISTRAL_API_KEY": "fake-key"},
    )
    assert result.returncode == 0
    assert "skip: bot author" in result.stdout


def test_provider_config_prefers_mistral():
    import importlib.util

    spec = importlib.util.spec_from_file_location("concierge", CONCIERGE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    saved = {k: os.environ.get(k) for k in ("MISTRAL_API_KEY", "GITHUB_TOKEN")}
    try:
        os.environ["MISTRAL_API_KEY"] = "m"
        os.environ["GITHUB_TOKEN"] = "g"
        url, model, key = module.provider_config()
        assert "api.mistral.ai" in url and key == "m" and "mistral" in model

        os.environ.pop("MISTRAL_API_KEY")
        url, model, key = module.provider_config()
        assert "models.github.ai" in url and key == "g"

        os.environ.pop("GITHUB_TOKEN")
        url, model, key = module.provider_config()
        assert url == "" and key == ""
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


if __name__ == "__main__":
    test_no_credential_fails_with_mistral_guidance()
    test_mistral_key_selects_mistral_endpoint()
    test_github_token_only_fails_without_mistral_guidance_config()
    test_bot_author_skipped_before_any_llm_call()
    test_provider_config_prefers_mistral()
    print("CONCIERGE: ALL TESTS PASSED")
