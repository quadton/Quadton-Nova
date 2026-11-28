"""SQLite-backed TaskRepository. Secrets are redacted before anything is written."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nova.core.tasks import Step, StepStatus, Task, TaskState
from nova.db.models import TaskRow, TaskStepRow
from nova.security import redact_secrets


def _aware(value: datetime | None) -> datetime | None:
    """SQLite drops time zones; every stored time is UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _task_row(task: Task) -> TaskRow:
    return TaskRow(
        id=task.id,
        request=redact_secrets(task.request),
        state=task.state.value,
        plan_json=json.dumps(task.plan),
        report=redact_secrets(task.report),
        error=redact_secrets(task.error) if task.error else None,
        tokens_used=task.tokens_used,
        conversation_id=task.conversation_id,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _step_row(task_id: str, step: Step) -> TaskStepRow:
    return TaskStepRow(
        task_id=task_id,
        idx=step.index,
        tool=step.tool,
        arguments_json=redact_secrets(json.dumps(step.arguments, default=str)),
        status=step.status.value,
        mutating=step.mutating,
        output=redact_secrets(step.output),
        started_at=step.started_at,
        finished_at=step.finished_at,
    )


def _to_step(row: TaskStepRow) -> Step:
    return Step(
        index=row.idx,
        tool=row.tool,
        arguments=json.loads(row.arguments_json),
        status=StepStatus(row.status),
        mutating=row.mutating,
        output=row.output,
        started_at=_aware(row.started_at),
        finished_at=_aware(row.finished_at),
    )


def _to_task(row: TaskRow, steps: list[Step]) -> Task:
    return Task(
        id=row.id,
        request=row.request,
        state=TaskState(row.state),
        plan=json.loads(row.plan_json),
        steps=steps,
        report=row.report,
        error=row.error,
        tokens_used=row.tokens_used,
        conversation_id=row.conversation_id,
        created_at=_aware(row.created_at) or datetime.now(UTC),
        updated_at=_aware(row.updated_at) or datetime.now(UTC),
    )


class SqlTaskRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def save(self, task: Task) -> None:
        async with self._sessions() as session, session.begin():
            await session.merge(_task_row(task))
            await session.flush()  # the task row must exist before its steps
            for step in task.steps:
                await session.merge(_step_row(task.id, step))

    async def get(self, task_id: str) -> Task | None:
        async with self._sessions() as session:
            row = await session.get(TaskRow, task_id)
            if row is None:
                return None
            step_rows = await session.scalars(
                select(TaskStepRow).where(TaskStepRow.task_id == task_id).order_by(TaskStepRow.idx)
            )
            return _to_task(row, [_to_step(r) for r in step_rows])

    async def list_recent(self, limit: int = 50) -> list[Task]:
        """Newest tasks first, without their steps (use ``get`` for the full record)."""
        async with self._sessions() as session:
            rows = await session.scalars(
                select(TaskRow).order_by(TaskRow.created_at.desc()).limit(limit)
            )
            return [_to_task(row, []) for row in rows]
