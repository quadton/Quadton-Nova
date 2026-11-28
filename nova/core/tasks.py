"""Task model, state machine, and repository interface. Standard library only."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol
from uuid import uuid4


class TaskState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATES = frozenset({TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELLED})

_ALLOWED: dict[TaskState, frozenset[TaskState]] = {
    TaskState.PENDING: frozenset({TaskState.RUNNING, TaskState.CANCELLED, TaskState.FAILED}),
    TaskState.RUNNING: frozenset(
        {
            TaskState.PAUSED,
            TaskState.WAITING_APPROVAL,
            TaskState.COMPLETED,
            TaskState.FAILED,
            TaskState.CANCELLED,
        }
    ),
    TaskState.PAUSED: frozenset({TaskState.RUNNING, TaskState.CANCELLED, TaskState.FAILED}),
    TaskState.WAITING_APPROVAL: frozenset(
        {TaskState.RUNNING, TaskState.CANCELLED, TaskState.FAILED}
    ),
}


class InvalidTransition(RuntimeError):
    """Raised when a task is moved to a state it cannot reach from its current one."""


class StepStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"  # tool succeeded; a change also passed its postcondition check
    FAILED = "failed"  # tool reported an error
    UNVERIFIED = "unverified"  # tool reported success but the change could not be confirmed
    DENIED = "denied"  # unknown tool, blocked by policy, or the user said no
    INVALID = "invalid"  # malformed arguments


@dataclass
class Step:
    """One tool call made while working on a task."""

    index: int
    tool: str
    arguments: dict[str, Any]
    status: StepStatus = StepStatus.RUNNING
    mutating: bool = False
    output: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None


@dataclass
class Task:
    id: str
    request: str
    state: TaskState = TaskState.PENDING
    plan: list[str] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    report: str = ""
    error: str | None = None
    tokens_used: int = 0
    conversation_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @classmethod
    def new(cls, request: str, conversation_id: str | None = None) -> Task:
        return cls(id=uuid4().hex, request=request, conversation_id=conversation_id)

    def transition(self, new_state: TaskState) -> None:
        if new_state not in _ALLOWED.get(self.state, frozenset()):
            raise InvalidTransition(f"cannot move task from {self.state} to {new_state}")
        self.state = new_state
        self.updated_at = datetime.now(UTC)


class TaskRepository(Protocol):
    """Where tasks are saved. ``save`` inserts or updates the task and all its steps."""

    async def save(self, task: Task) -> None: ...

    async def get(self, task_id: str) -> Task | None: ...

    async def list_recent(self, limit: int = 50) -> list[Task]: ...
