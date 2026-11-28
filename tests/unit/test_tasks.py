import pytest

from nova.core.tasks import TERMINAL_STATES, InvalidTransition, Task, TaskState


def test_normal_lifecycle_is_allowed():
    task = Task.new("do something")
    for state in (
        TaskState.RUNNING,
        TaskState.WAITING_APPROVAL,
        TaskState.RUNNING,
        TaskState.PAUSED,
        TaskState.RUNNING,
        TaskState.COMPLETED,
    ):
        task.transition(state)
    assert task.state is TaskState.COMPLETED


def test_pending_task_can_be_cancelled():
    task = Task.new("x")
    task.transition(TaskState.CANCELLED)
    assert task.state is TaskState.CANCELLED


def test_invalid_transitions_are_rejected():
    task = Task.new("x")
    with pytest.raises(InvalidTransition):
        task.transition(TaskState.COMPLETED)  # must run first
    assert task.state is TaskState.PENDING


def test_terminal_states_have_no_exit():
    for terminal in TERMINAL_STATES:
        task = Task.new("x")
        task.transition(TaskState.RUNNING)
        task.transition(terminal)
        for target in TaskState:
            with pytest.raises(InvalidTransition):
                task.transition(target)


def test_transition_updates_timestamp():
    task = Task.new("x")
    before = task.updated_at
    task.transition(TaskState.RUNNING)
    assert task.updated_at >= before


def test_new_tasks_get_unique_ids():
    assert Task.new("x").id != Task.new("x").id
