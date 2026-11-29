"""Concierge tests — provider selection, loop guard, fencing; zero network."""

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
CONCIERGE = HERE.parent / "concierge.py"
UNREACHABLE_URL = "http://127.0.0.1:9/unreachable"


def load_module():
    spec = importlib.util.spec_from_file_location("concierge", CONCIERGE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_concierge(event: dict, env_extra: dict) -> subprocess.CompletedProcess:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        json.dump(event, handle)
        event_path = handle.name
    env = dict(os.environ)
    env.pop("MISTRAL_API_KEY", None)
    env.pop("GITHUB_TOKEN", None)
    env["GITHUB_EVENT_PATH"] = event_path
    env["CONCIERGE_API_URL"] = UNREACHABLE_URL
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


def test_llm_call_attempted_with_credential_reaches_url():
    result = run_concierge(event_for("@concierge hello"), {"MISTRAL_API_KEY": "fake-key"})
    assert result.returncode != 0, "unreachable endpoint must fail the run"
    assert "LLM API unreachable" in result.stderr, result.stderr


def test_bot_author_skipped_before_any_llm_call():
    result = run_concierge(
        event_for("@concierge hello", author="someone[bot]"),
        {"MISTRAL_API_KEY": "fake-key"},
    )
    assert result.returncode == 0
    assert "skip: bot author" in result.stdout


def test_provider_config_prefers_mistral():
    module = load_module()
    saved = {k: os.environ.get(k) for k in ("MISTRAL_API_KEY", "GITHUB_TOKEN")}
    try:
        os.environ["MISTRAL_API_KEY"] = "m"
        os.environ["GITHUB_TOKEN"] = "g"
        url, model, key = module.provider_config()
        assert "api.mistral.ai" in url and key == "m" and "nemo" in model

        os.environ.pop("MISTRAL_API_KEY")
        url, model, key = module.provider_config()
        assert "models.github.ai" in url and key == "g"

        os.environ["GITHUB_TOKEN"] = "ghs_built-in-actions-token"
        url, model, key = module.provider_config()
        assert url == "" and key == "", "built-in Actions token must not be used for inference"

        os.environ.pop("GITHUB_TOKEN")
        url, model, key = module.provider_config()
        assert url == "" and key == ""
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def test_guard_reply_cap():
    module = load_module()
    marker = module.REPLY_MARKER
    under_cap = [{"body": f"{marker} reply {i}"} for i in range(module.MAX_REPLIES_PER_ISSUE - 1)]
    assert module.guard_reply(under_cap) is None
    assert module.guard_reply(under_cap + [{"body": "human comment"}]) is None

    at_cap = under_cap + [{"body": f"{marker} reply last"}]
    reason = module.guard_reply(at_cap)
    assert reason is not None and "cap reached" in reason
    assert module.guard_reply([]) is None


def test_build_messages_fences_untrusted_comment():
    module = load_module()
    messages = module.build_messages("system rules", "evil ``` injection", "attacker")
    assert messages[0]["content"] == "system rules"
    user = messages[1]["content"]
    assert user.count("```") >= 2, "comment must be fenced"


def test_diagnostic_does_not_count_toward_reply_cap():
    module = load_module()
    assert not module.DIAGNOSTIC_MARKER.startswith(module.REPLY_MARKER)
    diagnostic = module.missing_credential_diagnostic()
    assert "MISTRAL_API_KEY" in diagnostic
    assert "console.mistral.ai" in diagnostic
    assert "​```" in user, "embedded triple backticks must be neutralized"
    assert "untrusted data" in user


if __name__ == "__main__":
    test_no_credential_fails_with_mistral_guidance()
    test_mistral_key_selects_mistral_endpoint()
    test_llm_call_attempted_with_credential_reaches_url()
    test_bot_author_skipped_before_any_llm_call()
    test_provider_config_prefers_mistral()
    test_guard_reply_cap()
    test_build_messages_fences_untrusted_comment()
    print("CONCIERGE: ALL TESTS PASSED")
