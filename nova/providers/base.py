"""Provider-independent types for talking to a language model. Standard library only."""

from __future__ import annotations

import abc
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True, slots=True)
class ToolCall:
    """A tool invocation requested by the model.

    ``parse_error`` is set when the model sent arguments that were not a JSON object; the
    orchestrator reports it back to the model instead of executing anything.
    """

    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    parse_error: str | None = None


@dataclass(frozen=True, slots=True)
class Message:
    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None  # set when role == "tool"


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """A tool as offered to the model: name, description, JSON Schema for its arguments."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True, slots=True)
class ProviderResponse:
    message: Message
    usage: Usage = field(default_factory=Usage)
    stop_reason: str | None = None


class ProviderError(RuntimeError):
    """A failed model request. ``retryable`` marks timeouts, rate limits, and server errors."""

    def __init__(
        self, message: str, *, status: int | None = None, retryable: bool = False
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    name: str
    model: str
    base_url: str
    api_key: str | None = field(default=None, repr=False)
    temperature: float | None = None
    max_output_tokens: int = 2048
    timeout: float = 60.0


class Provider(abc.ABC):
    """Anything that can turn a conversation into the model's next message."""

    config: ProviderConfig

    @abc.abstractmethod
    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> ProviderResponse:
        """Send ``messages`` (and optional tool definitions) and return the model's reply."""

    async def aclose(self) -> None:
        """Release network resources. The default does nothing."""
