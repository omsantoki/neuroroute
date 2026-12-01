from __future__ import annotations

import pytest
from pydantic import ValidationError

from neuroroute.config import ModelSpec, Settings
from tests.conftest import FAKE_KEY


def test_minimal_config_only_openai_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    s = Settings(_env_file=None)
    assert s.openai_api_key.get_secret_value() == FAKE_KEY
    enabled = s.enabled_providers()
    assert enabled["openai"] is True
    assert not any(enabled[p] for p in ("groq", "gemini", "ollama", "tavily"))
    assert s.max_cost_per_query_usd > 0 and s.max_latency_ms > 0


def test_missing_openai_key_fails() -> None:
    with pytest.raises(ValidationError, match="openai_api_key"):
        Settings(_env_file=None)


def test_empty_openai_key_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "  ")
    with pytest.raises(ValidationError, match="OPENAI_API_KEY"):
        Settings(_env_file=None)


def test_env_values_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("MAX_COST_PER_QUERY_USD", "0.10")
    monkeypatch.setenv("GROQ_API_KEY", "")
    s = Settings(_env_file=None)
    assert s.max_cost_per_query_usd == pytest.approx(0.10)
    assert s.groq_api_key is None


def test_env_file_is_read(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = tmp_path / ".env"
    env.write_text(f"OPENAI_API_KEY={FAKE_KEY}\nMODEL_TIER1=groq:llama-small\n")
    s = Settings(_env_file=env)
    assert s.model_spec("model_tier1") == ModelSpec(provider="groq", model_id="llama-small")


@pytest.mark.parametrize(
    ("raw", "provider", "model_id"),
    [
        ("groq:llama-3.1-8b-instant", "groq", "llama-3.1-8b-instant"),
        ("gpt-5-mini", "openai", "gpt-5-mini"),
        ("OpenAI:gpt-5-nano", "openai", "gpt-5-nano"),
        ("ollama:llama3.2:3b", "ollama", "llama3.2:3b"),
    ],
)
def test_model_spec_parse(raw: str, provider: str, model_id: str) -> None:
    spec = ModelSpec.parse(raw)
    assert (spec.provider, spec.model_id) == (provider, model_id)


def test_model_spec_unknown_provider() -> None:
    with pytest.raises(ValueError, match="acme"):
        ModelSpec.parse("acme:model-x")


def test_unset_model_fails_with_setting_name(settings: Settings) -> None:
    with pytest.raises(ValueError, match="MODEL_VISION"):
        settings.model_spec("model_vision")


def test_secrets_not_in_repr(settings: Settings) -> None:
    text = f"{settings!r} {settings} {settings.model_dump()}"
    assert FAKE_KEY not in text


def test_blank_values_in_env_file_use_defaults(tmp_path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        f"OPENAI_API_KEY={FAKE_KEY}\nMAX_COST_PER_QUERY_USD=\nMAX_LATENCY_MS=\nQDRANT_URL=\n"
    )
    s = Settings(_env_file=env)
    assert s.max_cost_per_query_usd == pytest.approx(0.05)
    assert s.qdrant_url.startswith("http")


def test_env_example_lists_every_setting() -> None:
    from pathlib import Path

    example = Path(__file__).resolve().parents[1] / ".env.example"
    names = {line.split("=", 1)[0] for line in example.read_text().splitlines() if "=" in line}
    assert {field.upper() for field in Settings.model_fields} <= names
