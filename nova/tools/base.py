"""Tool definitions and the registry. Standard library only."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal


class Risk(StrEnum):
    """How much damage a tool can do. The permission policy decides per risk level."""

    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"


class ToolArgumentError(ValueError):
    """The model supplied arguments that do not match the tool's declared parameters."""


@dataclass(frozen=True, slots=True)
class Param:
    name: str
    type: Literal["string", "integer", "boolean"]
    description: str
    required: bool = True


@dataclass(frozen=True, slots=True)
class ToolResult:
    """Outcome of one tool run.

    ``verified`` is the result of the tool's own postcondition check: True if the intended
    change was observed afterwards, False if it was not, None if not applicable. Tools that
    change something (risk above READ) must set it; otherwise the orchestrator treats the
    step as unverified.
    """

    ok: bool
    output: str
    verified: bool | None = None


Handler = Callable[[dict[str, Any]], Awaitable[ToolResult]]

_PY_TYPES: dict[str, type] = {"string": str, "integer": int, "boolean": bool}


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    description: str
    params: tuple[Param, ...]
    risk: Risk
    handler: Handler

    @property
    def mutating(self) -> bool:
        return self.risk is not Risk.READ

    def json_schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {
            "type": "object",
            "properties": {
                p.name: {"type": p.type, "description": p.description} for p in self.params
            },
            "additionalProperties": False,
        }
        required = [p.name for p in self.params if p.required]
        if required:
            schema["required"] = required
        return schema

    def validate(self, arguments: Mapping[str, Any]) -> dict[str, Any]:
        """Return a cleaned copy of ``arguments`` or raise ToolArgumentError."""
        known = {p.name for p in self.params}
        unknown = sorted(set(arguments) - known)
        if unknown:
            raise ToolArgumentError(f"unknown argument(s): {', '.join(unknown)}")

        clean: dict[str, Any] = {}
        for param in self.params:
            if param.name not in arguments:
                if param.required:
                    raise ToolArgumentError(f"missing required argument: {param.name}")
                continue
            value = arguments[param.name]
            expected = _PY_TYPES[param.type]
            is_bool_for_int = expected is int and isinstance(value, bool)
            if not isinstance(value, expected) or is_bool_for_int:
                raise ToolArgumentError(f"argument '{param.name}' must be of type {param.type}")
            clean[param.name] = value
        return clean


class ToolRegistry:
    """The set of tools NOVA may use. A tool that is not registered cannot be called."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())
