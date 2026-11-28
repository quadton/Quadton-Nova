"""User-managed memory notes stored in SQLite.

Notes are saved only when the user (or a user-driven command) asks. Anything that looks like a
secret is refused. Retrieval is keyword matching: simple, predictable, and good enough until
there is a reason for full-text or embedding search.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nova.db.models import MemoryItemRow
from nova.security import contains_secret

KINDS = ("preference", "project", "fact")
MAX_CONTENT_CHARS = 2000
_SEARCH_POOL = 500  # newest items considered by relevant()
_MAX_QUERY_WORDS = 12


class MemoryValidationError(ValueError):
    """The note is empty, too long, or has an unknown kind."""


class SecretRejected(MemoryValidationError):
    """The note looks like it contains a secret, so it was not stored."""


@dataclass(frozen=True, slots=True)
class MemoryItem:
    id: int
    kind: str
    content: str
    created_at: datetime
    updated_at: datetime


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _to_item(row: MemoryItemRow) -> MemoryItem:
    return MemoryItem(
        row.id, row.kind, row.content, _aware(row.created_at), _aware(row.updated_at)
    )


def _clean(content: str) -> str:
    content = content.strip()
    if not content:
        raise MemoryValidationError("memory text is empty")
    if len(content) > MAX_CONTENT_CHARS:
        raise MemoryValidationError(f"memory text is longer than {MAX_CONTENT_CHARS} characters")
    if contains_secret(content):
        raise SecretRejected("this looks like a secret, so it was not saved")
    return content


class MemoryStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, content: str, kind: str = "fact") -> MemoryItem:
        if kind not in KINDS:
            raise MemoryValidationError(f"kind must be one of: {', '.join(KINDS)}")
        content = _clean(content)
        now = datetime.now(UTC)
        async with self._sessions() as session, session.begin():
            row = MemoryItemRow(kind=kind, content=content, created_at=now, updated_at=now)
            session.add(row)
            await session.flush()
            return _to_item(row)

    async def list(self, kind: str | None = None, limit: int = 100) -> list[MemoryItem]:
        stmt = select(MemoryItemRow).order_by(MemoryItemRow.id).limit(limit)
        if kind is not None:
            stmt = stmt.where(MemoryItemRow.kind == kind)
        async with self._sessions() as session:
            return [_to_item(row) for row in await session.scalars(stmt)]

    async def update(self, item_id: int, content: str) -> MemoryItem | None:
        content = _clean(content)
        async with self._sessions() as session, session.begin():
            row = await session.get(MemoryItemRow, item_id)
            if row is None:
                return None
            row.content = content
            row.updated_at = datetime.now(UTC)
            await session.flush()
            return _to_item(row)

    async def delete(self, item_id: int) -> bool:
        async with self._sessions() as session, session.begin():
            row = await session.get(MemoryItemRow, item_id)
            if row is None:
                return False
            await session.delete(row)
            return True

    async def relevant(self, query: str, limit: int = 5) -> list[str]:
        """Return up to ``limit`` notes sharing the most words with ``query``."""
        words = list(dict.fromkeys(re.findall(r"[a-z0-9_]{3,}", query.lower())))[:_MAX_QUERY_WORDS]
        if not words:
            return []
        stmt = select(MemoryItemRow).order_by(MemoryItemRow.id.desc()).limit(_SEARCH_POOL)
        async with self._sessions() as session:
            rows = list(await session.scalars(stmt))
        scored = [
            (sum(word in row.content.lower() for word in words), row.content) for row in rows
        ]
        scored = [pair for pair in scored if pair[0] > 0]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [content for _, content in scored[:limit]]
