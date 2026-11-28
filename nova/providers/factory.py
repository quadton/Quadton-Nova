"""Build a provider from application settings."""

from __future__ import annotations

import httpx

from nova.config import Settings
from nova.providers.anthropic import AnthropicProvider
from nova.providers.base import Provider, ProviderConfig
from nova.providers.openai_compat import OpenAICompatibleProvider

DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "anthropic": "https://api.anthropic.com",
    "ollama": "http://localhost:11434/v1",
}


class ProviderConfigError(ValueError):
    """Raised when the settings do not describe a usable provider."""


def config_from_settings(settings: Settings) -> ProviderConfig:
    name = settings.provider
    if not settings.model:
        raise ProviderConfigError(f"NOVA_MODEL is not set; choose a model for provider '{name}'")

    secret = getattr(settings, f"{name}_api_key", None)  # ollama has no key field
    api_key = secret.get_secret_value() if secret is not None else None
    if name != "ollama" and not api_key:
        raise ProviderConfigError(f"NOVA_{name.upper()}_API_KEY is not set")

    return ProviderConfig(
        name=name,
        model=settings.model,
        base_url=settings.base_url or DEFAULT_BASE_URLS[name],
        api_key=api_key,
        temperature=settings.temperature,
        max_output_tokens=settings.max_output_tokens,
        timeout=settings.request_timeout,
    )


def build_provider(settings: Settings, client: httpx.AsyncClient | None = None) -> Provider:
    config = config_from_settings(settings)
    if config.name == "anthropic":
        return AnthropicProvider(config, client)
    return OpenAICompatibleProvider(config, client)
