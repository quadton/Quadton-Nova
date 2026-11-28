import json

import httpx
import pytest

from nova.providers.anthropic import ANTHROPIC_VERSION, AnthropicProvider
from nova.providers.base import Message, ProviderConfig, ProviderError, ToolCall, ToolSpec
from nova.providers.openai_compat import OpenAICompatibleProvider

SPEC = ToolSpec("read_file", "Read a file", {"type": "object", "properties": {}})


def _config(name: str = "openai", temperature: float | None = 0.5) -> ProviderConfig:
    base = "https://example.test" if name == "anthropic" else "https://example.test/v1"
    return ProviderConfig(name, "model-x", base, "key-123", temperature, 100, 5)


def _provider(cls, handler, name: str = "openai", temperature: float | None = 0.5):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = cls(_config(name, temperature), client)
    provider.retry_delays = (0.0, 0.0)
    return provider


def _json_response(payload, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=payload)


OPENAI_TEXT = {
    "choices": [{"message": {"content": "Hi"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 7, "completion_tokens": 3},
}


# ----- OpenAI-compatible ---------------------------------------------------------------


async def test_openai_request_shape_and_headers():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return _json_response(OPENAI_TEXT)

    provider = _provider(OpenAICompatibleProvider, handler)
    await provider.complete([Message("system", "be brief"), Message("user", "hello")], [SPEC])

    assert seen["url"] == "https://example.test/v1/chat/completions"
    assert seen["auth"] == "Bearer key-123"
    body = seen["body"]
    assert body["model"] == "model-x"
    assert body["max_completion_tokens"] == 100
    assert "max_tokens" not in body
    assert body["temperature"] == 0.5
    assert body["messages"] == [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "hello"},
    ]
    assert body["tools"][0]["function"]["name"] == "read_file"


async def test_non_openai_servers_use_max_tokens_and_temperature_is_optional():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return _json_response(OPENAI_TEXT)

    provider = _provider(OpenAICompatibleProvider, handler, name="ollama", temperature=None)
    await provider.complete([Message("user", "hi")])
    assert seen["body"]["max_tokens"] == 100
    assert "max_completion_tokens" not in seen["body"]
    assert "temperature" not in seen["body"]
    assert "tools" not in seen["body"]


async def test_openai_parses_text_and_usage():
    provider = _provider(OpenAICompatibleProvider, lambda r: _json_response(OPENAI_TEXT))
    response = await provider.complete([Message("user", "hi")])
    assert response.message.content == "Hi"
    assert response.usage.total == 10
    assert response.stop_reason == "stop"


async def test_openai_parses_tool_calls():
    payload = {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'},
                        },
                        {"function": {"name": "list_directory", "arguments": {"path": "."}}},
                        {"id": "call_3", "function": {"name": "x", "arguments": "not json"}},
                        {"id": "call_4", "function": {"name": "y", "arguments": "[1]"}},
                    ],
                }
            }
        ]
    }
    provider = _provider(OpenAICompatibleProvider, lambda r: _json_response(payload))
    calls = (await provider.complete([Message("user", "hi")])).message.tool_calls

    assert calls[0] == ToolCall("call_1", "read_file", {"path": "a.txt"})
    assert calls[1] == ToolCall("call_1", "list_directory", {"path": "."})  # id falls back
    assert calls[2].parse_error is not None
    assert calls[3].parse_error is not None


async def test_openai_serializes_tool_calls_and_results():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["messages"] = json.loads(request.content)["messages"]
        return _json_response(OPENAI_TEXT)

    provider = _provider(OpenAICompatibleProvider, handler)
    history = [
        Message("user", "go"),
        Message("assistant", "", (ToolCall("c1", "read_file", {"path": "a"}),)),
        Message("tool", "result text", tool_call_id="c1"),
    ]
    await provider.complete(history)

    assistant, tool = seen["messages"][1], seen["messages"][2]
    assert assistant["content"] is None
    assert assistant["tool_calls"][0]["function"] == {
        "name": "read_file",
        "arguments": '{"path": "a"}',
    }
    assert tool == {"role": "tool", "tool_call_id": "c1", "content": "result text"}


async def test_http_error_is_mapped_and_does_not_leak_the_key():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="invalid api key")

    provider = _provider(OpenAICompatibleProvider, handler)
    with pytest.raises(ProviderError) as info:
        await provider.complete([Message("user", "hi")])
    assert info.value.status == 401
    assert info.value.retryable is False
    assert "key-123" not in str(info.value)


async def test_server_errors_are_retried_then_succeed():
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(503) if len(attempts) < 3 else _json_response(OPENAI_TEXT)

    provider = _provider(OpenAICompatibleProvider, handler)
    response = await provider.complete([Message("user", "hi")])
    assert response.message.content == "Hi"
    assert len(attempts) == 3


async def test_retries_are_bounded():
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(429)

    provider = _provider(OpenAICompatibleProvider, handler)
    with pytest.raises(ProviderError) as info:
        await provider.complete([Message("user", "hi")])
    assert info.value.retryable is True
    assert len(attempts) == 3  # first try plus two retries


async def test_client_errors_are_not_retried():
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(400, text="bad request")

    provider = _provider(OpenAICompatibleProvider, handler)
    with pytest.raises(ProviderError):
        await provider.complete([Message("user", "hi")])
    assert len(attempts) == 1


async def test_timeout_and_bad_payloads_become_provider_errors():
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ProviderError, match="timed out"):
        await _provider(OpenAICompatibleProvider, timeout).complete([Message("user", "hi")])

    provider = _provider(OpenAICompatibleProvider, lambda r: _json_response({"unexpected": 1}))
    with pytest.raises(ProviderError, match="unexpected response"):
        await provider.complete([Message("user", "hi")])

    not_json = _provider(OpenAICompatibleProvider, lambda r: httpx.Response(200, text="<html>"))
    with pytest.raises(ProviderError, match="not valid JSON"):
        await not_json.complete([Message("user", "hi")])


# ----- Anthropic -----------------------------------------------------------------------


async def test_anthropic_request_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return _json_response({"content": [{"type": "text", "text": "Hi"}]})

    provider = _provider(AnthropicProvider, handler, name="anthropic")
    await provider.complete(
        [Message("system", "rule one"), Message("system", "rule two"), Message("user", "hello")],
        [SPEC],
    )

    assert seen["url"] == "https://example.test/v1/messages"
    assert seen["headers"]["x-api-key"] == "key-123"
    assert seen["headers"]["anthropic-version"] == ANTHROPIC_VERSION
    body = seen["body"]
    assert body["system"] == "rule one\n\nrule two"
    assert body["max_tokens"] == 100
    assert body["messages"] == [{"role": "user", "content": "hello"}]
    assert body["tools"][0] == {
        "name": "read_file",
        "description": "Read a file",
        "input_schema": SPEC.parameters,
    }


async def test_anthropic_merges_tool_results_into_one_user_message():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["messages"] = json.loads(request.content)["messages"]
        return _json_response({"content": [{"type": "text", "text": "ok"}]})

    provider = _provider(AnthropicProvider, handler, name="anthropic")
    await provider.complete(
        [
            Message("user", "go"),
            Message(
                "assistant",
                "working",
                (ToolCall("t1", "read_file", {"path": "a"}), ToolCall("t2", "read_file", {})),
            ),
            Message("tool", "first", tool_call_id="t1"),
            Message("tool", "second", tool_call_id="t2"),
        ]
    )

    messages = seen["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[1]["content"][0] == {"type": "text", "text": "working"}
    assert messages[1]["content"][1]["type"] == "tool_use"
    assert [b["tool_use_id"] for b in messages[2]["content"]] == ["t1", "t2"]


async def test_anthropic_parses_text_tool_use_and_usage():
    payload = {
        "content": [
            {"type": "text", "text": "Looking."},
            {"type": "tool_use", "id": "tu1", "name": "read_file", "input": {"path": "a"}},
            {"type": "tool_use", "id": "tu2", "name": "bad", "input": "oops"},
        ],
        "usage": {"input_tokens": 11, "output_tokens": 4},
        "stop_reason": "tool_use",
    }
    provider = _provider(AnthropicProvider, lambda r: _json_response(payload), name="anthropic")
    response = await provider.complete([Message("user", "hi")])

    assert response.message.content == "Looking."
    assert response.message.tool_calls[0] == ToolCall("tu1", "read_file", {"path": "a"})
    assert response.message.tool_calls[1].parse_error is not None
    assert response.usage.total == 15
    assert response.stop_reason == "tool_use"


async def test_anthropic_rejects_unexpected_shape():
    provider = _provider(AnthropicProvider, lambda r: _json_response({"foo": 1}), name="anthropic")
    with pytest.raises(ProviderError, match="unexpected response"):
        await provider.complete([Message("user", "hi")])
