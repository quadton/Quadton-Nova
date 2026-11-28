import pytest

from nova.config import Settings
from nova.providers.anthropic import AnthropicProvider
from nova.providers.factory import (
    DEFAULT_BASE_URLS,
    ProviderConfigError,
    build_provider,
    config_from_settings,
)
from nova.providers.openai_compat import OpenAICompatibleProvider


def _settings(tmp_path, **overrides) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path, **overrides)


def test_model_is_required(tmp_path):
    with pytest.raises(ProviderConfigError, match="NOVA_MODEL"):
        config_from_settings(_settings(tmp_path, openai_api_key="k"))


def test_api_key_is_required_except_for_ollama(tmp_path):
    with pytest.raises(ProviderConfigError, match="NOVA_OPENAI_API_KEY"):
        config_from_settings(_settings(tmp_path, model="m"))
    config = config_from_settings(_settings(tmp_path, provider="ollama", model="llama"))
    assert config.api_key is None


def test_config_uses_provider_defaults_and_overrides(tmp_path):
    config = config_from_settings(
        _settings(
            tmp_path,
            provider="openrouter",
            model="m",
            openrouter_api_key="secret-value",
            temperature=0.3,
            max_output_tokens=500,
            request_timeout=12,
        )
    )
    assert config.base_url == DEFAULT_BASE_URLS["openrouter"]
    assert config.api_key == "secret-value"
    assert (config.temperature, config.max_output_tokens, config.timeout) == (0.3, 500, 12)

    custom = config_from_settings(
        _settings(tmp_path, model="m", openai_api_key="k", base_url="http://proxy.test/v1")
    )
    assert custom.base_url == "http://proxy.test/v1"


def test_build_provider_picks_the_right_class(tmp_path):
    anthropic = build_provider(
        _settings(tmp_path, provider="anthropic", model="m", anthropic_api_key="k")
    )
    gemini = build_provider(_settings(tmp_path, provider="gemini", model="m", gemini_api_key="k"))
    assert isinstance(anthropic, AnthropicProvider)
    assert isinstance(gemini, OpenAICompatibleProvider)


def test_api_keys_are_hidden_from_repr(tmp_path):
    settings = _settings(tmp_path, openai_api_key="sk-very-secret-value")
    assert "very-secret" not in repr(settings)
    config = config_from_settings(settings.model_copy(update={"model": "m"}))
    assert "very-secret" not in repr(config)
