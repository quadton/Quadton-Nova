"""End to end: orchestrator, real tools, and the real database, with a scripted model."""

from fakes import PLAN_NEEDS_TOOLS, FakeProvider, call, reply, tool_reply

from nova.app import NovaApp
from nova.core.tasks import StepStatus, TaskState


async def _run(settings, provider, auto_approve: bool):
    app = await NovaApp.create(settings)
    try:
        app.bus.subscribe(
            "approval.requested",
            lambda e: app.approvals.resolve(e.payload["approval_id"], auto_approve),
        )
        orchestrator = app.create_orchestrator(provider=provider)
        task = await orchestrator.submit("write a note", conversation_id="conv1")
        task = await orchestrator.wait(task.id)
        saved = await app.tasks.get(task.id)
        history = await app.conversations.recent("conv1")
        return task, saved, history
    finally:
        await app.close()


async def test_approved_write_changes_the_file_and_is_saved(settings, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    settings = settings.model_copy(update={"workspace_dirs": str(work)})
    provider = FakeProvider(
        [
            reply(PLAN_NEEDS_TOOLS),
            tool_reply(call("write_file", {"path": "note.txt", "content": "hello"})),
            reply("Created note.txt."),
        ]
    )
    task, saved, history = await _run(settings, provider, auto_approve=True)

    assert (work / "note.txt").read_text() == "hello"
    assert task.state is TaskState.COMPLETED
    assert saved is not None
    assert saved.state is TaskState.COMPLETED
    assert saved.steps[0].tool == "write_file"
    assert saved.steps[0].status is StepStatus.SUCCEEDED
    assert history[0] == ("user", "write a note")
    assert history[1][0] == "assistant"


async def test_denied_write_leaves_the_file_system_untouched(settings, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    settings = settings.model_copy(update={"workspace_dirs": str(work)})
    provider = FakeProvider(
        [
            reply(PLAN_NEEDS_TOOLS),
            tool_reply(call("write_file", {"path": "note.txt", "content": "hello"})),
            reply("I could not create it."),
        ]
    )
    _, saved, _ = await _run(settings, provider, auto_approve=False)

    assert not (work / "note.txt").exists()
    assert saved is not None
    assert saved.steps[0].status is StepStatus.DENIED


async def test_file_tools_refuse_everything_without_workspace_dirs(settings, tmp_path):
    (tmp_path / "secret.txt").write_text("x")
    provider = FakeProvider(
        [
            reply(PLAN_NEEDS_TOOLS),
            tool_reply(call("read_file", {"path": str(tmp_path / "secret.txt")})),
            reply("No access."),
        ]
    )
    _, saved, _ = await _run(settings, provider, auto_approve=False)

    assert saved is not None
    assert saved.steps[0].status is StepStatus.FAILED
    assert "NOVA_WORKSPACE_DIRS" in saved.steps[0].output


async def test_secrets_in_written_content_are_redacted_in_the_audit_record(settings, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    settings = settings.model_copy(update={"workspace_dirs": str(work)})
    content = "token placeholder sk-abcdefghijklmnopqrstuvwx"
    provider = FakeProvider(
        [
            reply(PLAN_NEEDS_TOOLS),
            tool_reply(call("write_file", {"path": "n.txt", "content": content})),
            reply("Done."),
        ]
    )
    _, saved, _ = await _run(settings, provider, auto_approve=True)

    assert (work / "n.txt").read_text() == content  # the user's file is written as asked
    assert saved is not None
    assert "sk-abc" not in saved.steps[0].arguments["content"]
