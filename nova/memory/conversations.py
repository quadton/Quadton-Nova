"""Conversation history stored in SQLite. Secrets are redacted before saving."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nova.db.models import ConversationMessageRow
from nova.security import redact_secrets

MAX_MESSAGE_CHARS = 20_000
ROLES = ("user", "assistant")


class ConversationStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, conversation_id: str, role: str, content: str) -> None:
        if role not in ROLES:
            raise ValueError(f"role must be one of: {', '.join(ROLES)}")
        async with self._sessions() as session, session.begin():
            session.add(
                ConversationMessageRow(
                    conversation_id=conversation_id,
                    role=role,
                    content=redact_secrets(content)[:MAX_MESSAGE_CHARS],
                    created_at=datetime.now(UTC),
                )
            )

    async def recent(self, conversation_id: str, limit: int = 10) -> list[tuple[str, str]]:
        """The last ``limit`` messages as (role, content), oldest first."""
        stmt = (
            select(ConversationMessageRow)
            .where(ConversationMessageRow.conversation_id == conversation_id)
            .order_by(ConversationMessageRow.id.desc())
            .limit(limit)
        )
        async with self._sessions() as session:
            rows = list(await session.scalars(stmt))
        return [(row.role, row.content) for row in reversed(rows)]

    async def clear(self, conversation_id: str) -> int:
        """Delete a conversation. Returns the number of messages removed."""
        stmt = delete(ConversationMessageRow).where(
            ConversationMessageRow.conversation_id == conversation_id
        )
        async with self._sessions() as session, session.begin():
            result = await session.execute(stmt)
            return result.rowcount or 0
