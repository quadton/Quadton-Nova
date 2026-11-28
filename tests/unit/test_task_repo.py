from datetime import timedelta

from nova.core.task_repo import SqlTaskRepository
from nova.core.tasks import Step, StepStatus, Task, TaskState


def _task_with_steps() -> Task:
    task = Task.new("organize my files", conversation_id="conv1")
    task.plan = ["look", "act"]
    task.tokens_used = 42
    task.steps = [
        Step(0, "list_directory", {"path": "."}, StepStatus.SUCCEEDED, False, "[file] a.txt"),
        Step(1, "write_file", {"path": "a", "content": "b"}, StepStatus.UNVERIFIED, True, "wrote"),
    ]
    return task


async def test_save_and_get_round_trip(sessions):
    repo = SqlTaskRepository(sessions)
    task = _task_with_steps()
    await repo.save(task)

    loaded = await repo.get(task.id)
    assert loaded is not None
    assert loaded.request == "organize my files"
    assert loaded.state is TaskState.PENDING
    assert loaded.plan == ["look", "act"]
    assert loaded.tokens_used == 42
    assert loaded.conversation_id == "conv1"
    assert [s.tool for s in loaded.steps] == ["list_directory", "write_file"]
    assert loaded.steps[0].arguments == {"path": "."}
    assert loaded.steps[1].status is StepStatus.UNVERIFIED
    assert loaded.steps[1].mutating is True
    assert loaded.created_at.tzinfo is not None


async def test_save_updates_existing_task_and_steps(sessions):
    repo = SqlTaskRepository(sessions)
    task = _task_with_steps()
    await repo.save(task)

    task.transition(TaskState.RUNNING)
    task.steps[1].status = StepStatus.SUCCEEDED
    task.steps.append(Step(2, "read_file", {"path": "a"}, StepStatus.SUCCEEDED, False, "b"))
    task.report = "done"
    await repo.save(task)

    loaded = await repo.get(task.id)
    assert loaded is not None
    assert loaded.state is TaskState.RUNNING
    assert loaded.report == "done"
    assert len(loaded.steps) == 3
    assert loaded.steps[1].status is StepStatus.SUCCEEDED


async def test_get_unknown_task_returns_none(sessions):
    assert await SqlTaskRepository(sessions).get("missing") is None


async def test_list_recent_returns_newest_first_without_steps(sessions):
    repo = SqlTaskRepository(sessions)
    first, second = Task.new("first"), Task.new("second")
    second.created_at = first.created_at + timedelta(seconds=1)  # coarse clocks can tie
    await repo.save(first)
    await repo.save(second)
    recent = await repo.list_recent()
    assert [t.request for t in recent] == ["second", "first"]
    assert all(t.steps == [] for t in recent)


async def test_secrets_are_redacted_before_storage(sessions):
    repo = SqlTaskRepository(sessions)
    task = Task.new("use sk-abcdefghijklmnopqrstuvwx for this")
    task.steps = [
        Step(0, "write_file", {"content": "key=sk-abcdefghijklmnopqrstuvwx"}, output="ok")
    ]
    task.report = "stored sk-abcdefghijklmnopqrstuvwx"
    await repo.save(task)

    loaded = await repo.get(task.id)
    assert loaded is not None
    assert "sk-abc" not in loaded.request
    assert "sk-abc" not in loaded.report
    assert "sk-abc" not in loaded.steps[0].arguments["content"]
    assert "[REDACTED]" in loaded.request
