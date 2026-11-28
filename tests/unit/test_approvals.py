import asyncio

import pytest

from nova.core.approvals import ApprovalBroker, ApprovalRequest
from nova.core.events import EventBus
from nova.tools.base import Risk


def _request(approval_id: str = "a1") -> ApprovalRequest:
    return ApprovalRequest(approval_id, "t1", "write_file", Risk.WRITE, {"path": "x"}, "summary")


async def test_approval_is_granted_by_resolve():
    broker = ApprovalBroker(EventBus(), timeout=2)
    waiter = asyncio.create_task(broker.request(_request()))
    await asyncio.sleep(0)
    assert [r.id for r in broker.pending()] == ["a1"]
    assert broker.resolve("a1", True) is True
    assert await waiter is True
    assert broker.pending() == []


async def test_denial_returns_false():
    broker = ApprovalBroker(EventBus(), timeout=2)
    waiter = asyncio.create_task(broker.request(_request()))
    await asyncio.sleep(0)
    broker.resolve("a1", False)
    assert await waiter is False


async def test_timeout_counts_as_denial():
    broker = ApprovalBroker(EventBus(), timeout=0.05)
    assert await broker.request(_request()) is False
    assert broker.pending() == []


async def test_unknown_or_repeated_resolve_returns_false():
    broker = ApprovalBroker(EventBus(), timeout=2)
    assert broker.resolve("nope", True) is False
    waiter = asyncio.create_task(broker.request(_request()))
    await asyncio.sleep(0)
    assert broker.resolve("a1", True) is True
    assert broker.resolve("a1", False) is False
    assert await waiter is True


async def test_events_are_published():
    bus = EventBus()
    seen = []
    bus.subscribe("*", lambda event: seen.append((event.topic, dict(event.payload))))
    broker = ApprovalBroker(bus, timeout=2)
    waiter = asyncio.create_task(broker.request(_request()))
    await asyncio.sleep(0)
    broker.resolve("a1", True)
    await waiter
    assert seen[0][0] == "approval.requested"
    assert seen[0][1]["approval_id"] == "a1"
    assert seen[0][1]["summary"] == "summary"
    assert seen[1] == (
        "approval.resolved",
        {"approval_id": "a1", "task_id": "t1", "approved": True},
    )


async def test_cancellation_clears_pending_request():
    broker = ApprovalBroker(EventBus(), timeout=5)
    waiter = asyncio.create_task(broker.request(_request()))
    await asyncio.sleep(0)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert broker.pending() == []
