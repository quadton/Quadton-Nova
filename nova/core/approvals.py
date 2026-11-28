"""Approval requests: a task asks, a user interface answers."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from nova.core.events import Event, EventBus
from nova.tools.base import Risk

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ApprovalRequest:
    id: str
    task_id: str
    tool: str
    risk: Risk
    arguments: Mapping[str, Any]
    summary: str


class ApprovalBroker:
    """Holds pending approvals. Anything that is not an explicit yes is a no.

    ``request`` waits for ``resolve`` and denies on timeout or cancellation. A user interface
    learns about new requests from the ``approval.requested`` event and answers with
    ``resolve``.
    """

    def __init__(self, bus: EventBus, timeout: float = 120.0) -> None:
        self._bus = bus
        self._timeout = timeout
        self._pending: dict[str, tuple[ApprovalRequest, asyncio.Future[bool]]] = {}

    def pending(self) -> list[ApprovalRequest]:
        return [request for request, _ in self._pending.values()]

    def resolve(self, approval_id: str, approved: bool) -> bool:
        """Answer a pending request. Returns False if it is unknown or already answered."""
        entry = self._pending.get(approval_id)
        if entry is None or entry[1].done():
            return False
        entry[1].set_result(approved)
        return True

    async def request(self, request: ApprovalRequest) -> bool:
        future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._pending[request.id] = (request, future)
        approved = False
        reason = "denied"
        try:
            await self._bus.publish(
                Event(
                    "approval.requested",
                    {
                        "approval_id": request.id,
                        "task_id": request.task_id,
                        "tool": request.tool,
                        "risk": request.risk.value,
                        "summary": request.summary,
                    },
                )
            )
            approved = await asyncio.wait_for(future, self._timeout)
            reason = "approved" if approved else "denied by user"
        except TimeoutError:
            reason = "timed out"
        finally:
            self._pending.pop(request.id, None)
            logger.info(
                "approval resolved",
                extra={"approval_id": request.id, "tool": request.tool, "result": reason},
            )
        await self._bus.publish(
            Event(
                "approval.resolved",
                {"approval_id": request.id, "task_id": request.task_id, "approved": approved},
            )
        )
        return approved
