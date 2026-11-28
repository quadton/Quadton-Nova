"""Test doubles and builders shared by the orchestrator tests."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any

from nova.core.approvals import ApprovalBroker
from nova.core.events import Event, EventBus
from nova.core.orchestrator import Limits, Orchestrator
from nova.core.permissions import PermissionPolicy
from nova.core.tasks import Task
from nova.providers.base import (
    Message,
    Provider,
    ProviderConfig,
    ProviderResponse,
    ToolCall,
    Usage,
)
from nova.tools.base import Handler, Param, Risk, Tool, ToolRegistry, ToolResult

PLAN_NEEDS_TOOLS = '{"needs_tools": true, "answer": null, "plan": ["do the thing"]}'


def plan_direct(answer: str) -> str:
    return json.dumps({"needs_tools": False, "answer": answer, "plan": []})


def reply(text: str, tokens: int = 10) -> ProviderResponse:
    return ProviderResponse(Message("assistant", text), Usage(tokens, 0))


def tool_reply(*calls: ToolCall, tokens: int = 10) -> ProviderResponse:
    return ProviderResponse(Message("assistant", "", tuple(calls)), Usage(tokens, 0))


def call(name: str, arguments: dict[str, Any] | None = None, call_id: str = "c1") -> ToolCall:
    return ToolCall(call_id, name, arguments or {})


class FakeProvider(Provider):
    """Returns scripted responses in order and records every request it receives."""

    def __init__(self, responses: list[ProviderResponse | Exception]) -> None:
        self.config = ProviderConfig("fake", "fake-model", "http://fake.invalid")
        self.responses = list(responses)
        self.calls: list[tuple[list[Message], list[Any]]] = []

    async def complete(self, messages, tools=()):
        self.calls.append((list(messages), list(tools)))
        if not self.responses:
            raise AssertionError("FakeProvider has no scripted response left")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class InMemoryTaskRepository:
    def __init__(self) -> None:
        self.tasks: dict[str, Task] = {}

    async def save(self, task: Task) -> None:
        self.tasks[task.id] = copy.deepcopy(task)

    async def get(self, task_id: str) -> Task | None:
        task = self.tasks.get(task_id)
        return copy.deepcopy(task) if task else None

    async def list_recent(self, limit: int = 50) -> list[Task]:
        return list(self.tasks.values())[-limit:]


class FakeMemory:
    def __init__(self, notes: list[str]) -> None:
        self.notes = notes

    async def relevant(self, query: str, limit: int = 5) -> list[str]:
        return self.notes


class BrokenMemory:
    async def relevant(self, query: str, limit: int = 5) -> list[str]:
        raise RuntimeError("database is locked")


class FakeConversations:
    def __init__(self, rows: list[tuple[str, str]] | None = None) -> None:
        self.rows = rows or []
        self.added: list[tuple[str, str, str]] = []

    async def recent(self, conversation_id: str, limit: int = 10) -> list[tuple[str, str]]:
        return self.rows

    async def add(self, conversation_id: str, role: str, content: str) -> None:
        self.added.append((conversation_id, role, content))


def make_tool(name: str, risk: Risk, handler: Handler, params: tuple[Param, ...] = ()) -> Tool:
    return Tool(name, f"test tool {name}", params, risk, handler)


def echo_tool() -> Tool:
    async def handler(args: dict[str, Any]) -> ToolResult:
        return ToolResult(True, f"echo: {args['text']}")

    return make_tool("echo", Risk.READ, handler, (Param("text", "string", "text to echo"),))


def write_tool(seen: list[dict[str, Any]], verified: bool | None = True) -> Tool:
    async def handler(args: dict[str, Any]) -> ToolResult:
        seen.append(args)
        return ToolResult(True, "wrote it", verified)

    return make_tool("write", Risk.WRITE, handler, (Param("path", "string", "file path"),))


@dataclass
class Rig:
    orchestrator: Orchestrator
    bus: EventBus
    repo: InMemoryTaskRepository
    approvals: ApprovalBroker
    provider: FakeProvider
    events: list[Event]

    def states(self) -> list[str]:
        return [e.payload["state"] for e in self.events if e.topic == "task.state"]


def build(
    provider: FakeProvider,
    tools: tuple[Tool, ...] = (),
    *,
    policy: PermissionPolicy | None = None,
    limits: Limits | None = None,
    approval_timeout: float = 1.0,
    auto_approve: bool | None = None,
    memory: FakeMemory | None = None,
    conversations: FakeConversations | None = None,
) -> Rig:
    bus = EventBus()
    events: list[Event] = []
    bus.subscribe("*", events.append)
    registry = ToolRegistry()
    for tool in tools:
        registry.register(tool)
    approvals = ApprovalBroker(bus, approval_timeout)
    if auto_approve is not None:
        bus.subscribe(
            "approval.requested",
            lambda e: approvals.resolve(e.payload["approval_id"], auto_approve),
        )
    repo = InMemoryTaskRepository()
    orchestrator = Orchestrator(
        provider=provider,
        tools=registry,
        policy=policy or PermissionPolicy(),
        approvals=approvals,
        repo=repo,
        bus=bus,
        limits=limits,
        memory=memory,
        conversations=conversations,
    )
    return Rig(orchestrator, bus, repo, approvals, provider, events)


async def run(rig: Rig, request: str = "do it") -> Task:
    task = await rig.orchestrator.submit(request)
    return await rig.orchestrator.wait(task.id)
