"""Provider for the native Anthropic Messages API."""

from __future__ import annotations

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

ANTHROPIC_VERSION = "2023-06-01"


def _convert(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Convert messages to Anthropic's format. System messages are sent separately."""
    wire: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "system":
            continue
        if message.role == "tool":
            block = {
                "type": "tool_result",
                "tool_use_id": message.tool_call_id,
                "content": message.content,
            }
            # All results for one assistant turn go in a single user message.
            if wire and wire[-1]["role"] == "user" and isinstance(wire[-1]["content"], list):
                wire[-1]["content"].append(block)
            else:
                wire.append({"role": "user", "content": [block]})
        elif message.role == "assistant":
            blocks: list[dict[str, Any]] = []
            if message.content:
                blocks.append({"type": "text", "text": message.content})
            for call in message.tool_calls:
                blocks.append(
                    {"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments}
                )
            wire.append({"role": "assistant", "content": blocks or [{"type": "text", "text": "."}]})
        else:
            wire.append({"role": "user", "content": message.content})
    return wire


class AnthropicProvider(HttpProvider):
    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> ProviderResponse:
        config = self.config
        body: dict[str, Any] = {
            "model": config.model,
            "max_tokens": config.max_output_tokens,
            "messages": _convert(messages),
        }
        system = "\n\n".join(m.content for m in messages if m.role == "system" and m.content)
        if system:
            body["system"] = system
        if config.temperature is not None:
            body["temperature"] = config.temperature
        if tools:
            body["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]

        headers = {"content-type": "application/json", "anthropic-version": ANTHROPIC_VERSION}
        if config.api_key:
            headers["x-api-key"] = config.api_key
        url = config.base_url.rstrip("/") + "/v1/messages"
        return self._parse(await self._post_json(url, headers, body))

    def _parse(self, data: dict[str, Any]) -> ProviderResponse:
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ProviderError(f"{self.config.name}: unexpected response shape")

        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for block in blocks:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                text_parts.append(str(block.get("text", "")))
            elif block.get("type") == "tool_use":
                raw_input = block.get("input")
                call_id, name = str(block.get("id", "")), str(block.get("name", ""))
                if isinstance(raw_input, dict):
                    calls.append(ToolCall(call_id, name, raw_input))
                else:
                    calls.append(
                        ToolCall(call_id, name, {}, parse_error="input was not a JSON object")
                    )

        usage = data.get("usage") or {}
        return ProviderResponse(
            message=Message(
                role="assistant", content="".join(text_parts), tool_calls=tuple(calls)
            ),
            usage=Usage(
                input_tokens=int(usage.get("input_tokens") or 0),
                output_tokens=int(usage.get("output_tokens") or 0),
            ),
            stop_reason=data.get("stop_reason"),
        )
