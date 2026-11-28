"""Provider for OpenAI-style chat completions.

Covers OpenAI, OpenRouter, Google Gemini (OpenAI-compatible endpoint), and Ollama; they differ
only in base URL, API key, and model name.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from nova.providers.base import (
    Message,
    ProviderError,
    ProviderResponse,
    ToolCall,
    ToolSpec,
    Usage,
)
from nova.providers.http import HttpProvider


def _to_wire(message: Message) -> dict[str, Any]:
    if message.role == "tool":
        return {
            "role": "tool",
            "tool_call_id": message.tool_call_id,
            "content": message.content,
        }
    wire: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        wire["content"] = message.content or None
        wire["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in message.tool_calls
        ]
    return wire


def _parse_tool_call(raw: Any, index: int) -> ToolCall:
    try:
        function = raw["function"]
        name = str(function["name"])
    except (KeyError, TypeError) as exc:
        raise ProviderError("unexpected tool call shape in response") from exc
    call_id = str(raw.get("id") or f"call_{index}")

    raw_args = function.get("arguments")
    if raw_args in (None, ""):
        return ToolCall(call_id, name, {})
    if isinstance(raw_args, dict):  # some servers return an object instead of a JSON string
        return ToolCall(call_id, name, raw_args)
    try:
        parsed = json.loads(raw_args)
    except (TypeError, ValueError):
        return ToolCall(call_id, name, {}, parse_error="arguments were not valid JSON")
    if not isinstance(parsed, dict):
        return ToolCall(call_id, name, {}, parse_error="arguments were not a JSON object")
    return ToolCall(call_id, name, parsed)


class OpenAICompatibleProvider(HttpProvider):
    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> ProviderResponse:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        url = self.config.base_url.rstrip("/") + "/chat/completions"
        data = await self._post_json(url, headers, self._build_body(messages, tools))
        return self._parse(data)

    def _build_body(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec]
    ) -> dict[str, Any]:
        config = self.config
        # OpenAI's newer models reject max_tokens; the other servers still expect it.
        limit_key = "max_completion_tokens" if config.name == "openai" else "max_tokens"
        body: dict[str, Any] = {
            "model": config.model,
            "messages": [_to_wire(m) for m in messages],
            limit_key: config.max_output_tokens,
        }
        if config.temperature is not None:
            body["temperature"] = config.temperature
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in tools
            ]
        return body

    def _parse(self, data: dict[str, Any]) -> ProviderResponse:
        try:
            choice = data["choices"][0]
            raw_message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.config.name}: unexpected response shape") from exc

        calls = tuple(
            _parse_tool_call(raw, index)
            for index, raw in enumerate(raw_message.get("tool_calls") or [])
        )
        usage = data.get("usage") or {}
        return ProviderResponse(
            message=Message(
                role="assistant",
                content=raw_message.get("content") or "",
                tool_calls=calls,
            ),
            usage=Usage(
                input_tokens=int(usage.get("prompt_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
            ),
            stop_reason=choice.get("finish_reason"),
        )
