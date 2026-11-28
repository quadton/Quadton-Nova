"""Shared HTTP plumbing for providers: error mapping and bounded retries."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from nova.providers.base import Provider, ProviderConfig, ProviderError

logger = logging.getLogger(__name__)

_EXCERPT_CHARS = 300


def _excerpt(text: str) -> str:
    collapsed = " ".join(text.split())
    return collapsed if len(collapsed) <= _EXCERPT_CHARS else collapsed[:_EXCERPT_CHARS] + "..."


class HttpProvider(Provider):
    """Base class for providers that POST JSON to an HTTP API."""

    # Seconds to wait before each retry of a retryable failure. Tests shorten this.
    retry_delays: tuple[float, ...] = (1.0, 2.0)

    def __init__(self, config: ProviderConfig, client: httpx.AsyncClient | None = None) -> None:
        self.config = config
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=config.timeout)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _post_json(
        self, url: str, headers: dict[str, str], body: dict[str, Any]
    ) -> dict[str, Any]:
        attempt = 0
        while True:
            try:
                return await self._post_once(url, headers, body)
            except ProviderError as exc:
                if not exc.retryable or attempt >= len(self.retry_delays):
                    raise
                delay = self.retry_delays[attempt]
                attempt += 1
                logger.warning(
                    "provider request failed, retrying",
                    extra={"provider": self.config.name, "attempt": attempt, "delay": delay},
                )
                await asyncio.sleep(delay)

    async def _post_once(
        self, url: str, headers: dict[str, str], body: dict[str, Any]
    ) -> dict[str, Any]:
        name = self.config.name
        try:
            response = await self._client.post(url, headers=headers, json=body)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{name}: request timed out", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"{name}: network error ({type(exc).__name__})", retryable=True
            ) from exc

        if response.status_code >= 400:
            retryable = response.status_code in (408, 409, 429) or response.status_code >= 500
            raise ProviderError(
                f"{name}: HTTP {response.status_code}: {_excerpt(response.text)}",
                status=response.status_code,
                retryable=retryable,
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError(f"{name}: response was not valid JSON") from exc
        if not isinstance(data, dict):
            raise ProviderError(f"{name}: unexpected response shape")
        return data
