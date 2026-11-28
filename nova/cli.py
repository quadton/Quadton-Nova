"""Command-line interface for trying NOVA before the desktop interface exists.

    nova ask "list the files in my project"     run a task (asks before changing anything)
    nova memory list | add TEXT | delete ID     inspect and manage stored notes
    nova tasks                                  show recent tasks
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from nova.app import NovaApp
from nova.config import Settings
from nova.core.events import Event
from nova.core.tasks import TaskState
from nova.memory.store import KINDS, MemoryValidationError
from nova.providers.factory import ProviderConfigError


def _print_plan(event: Event) -> None:
    for number, step in enumerate(event.payload["plan"], 1):
        print(f"  plan {number}. {step}")


def _print_step_started(event: Event) -> None:
    print(f"  running {event.payload['tool']} ...")


def _print_step_finished(event: Event) -> None:
    print(f"  {event.payload['tool']}: {event.payload['status']}")


async def _cmd_ask(args: argparse.Namespace) -> int:
    settings = Settings()
    if args.dir:
        extra = [str(Path(d).resolve()) for d in args.dir]
        dirs = [d for d in [*settings.workspace_dirs.split(os.pathsep), *extra] if d]
        settings = settings.model_copy(update={"workspace_dirs": os.pathsep.join(dirs)})

    app = await NovaApp.create(settings)
    prompts: set[asyncio.Task[None]] = set()
    try:
        try:
            orchestrator = app.create_orchestrator()
        except ProviderConfigError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

        async def ask_user(event: Event) -> None:
            payload = event.payload
            try:
                answer = await asyncio.to_thread(input, f"\nApprove {payload['summary']}? [y/N] ")
            except EOFError:
                answer = ""
            app.approvals.resolve(payload["approval_id"], answer.strip().lower() in ("y", "yes"))

        def on_approval(event: Event) -> None:
            # Do not block the event bus while waiting for the person to answer.
            prompt = asyncio.get_running_loop().create_task(ask_user(event))
            prompts.add(prompt)
            prompt.add_done_callback(prompts.discard)

        app.bus.subscribe("approval.requested", on_approval)
        app.bus.subscribe("task.planned", _print_plan)
        app.bus.subscribe("step.started", _print_step_started)
        app.bus.subscribe("step.finished", _print_step_finished)

        task = await orchestrator.submit(args.request, conversation_id=args.conversation)
        task = await orchestrator.wait(task.id)
        print()
        print(task.report or f"Task {task.state.value}: {task.error}")
        if task.state is not TaskState.COMPLETED and task.report and task.error:
            print(f"\nTask {task.state.value}: {task.error}")
        print(f"\n[task {task.id}, {task.tokens_used} tokens]")
        return 0 if task.state is TaskState.COMPLETED else 1
    finally:
        await app.close()


async def _cmd_memory(args: argparse.Namespace) -> int:
    app = await NovaApp.create()
    try:
        if args.action == "list":
            for item in await app.memory.list():
                print(f"{item.id}\t{item.kind}\t{item.content}")
            return 0
        if args.action == "add":
            try:
                item = await app.memory.add(args.value, kind=args.kind)
            except MemoryValidationError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
            print(f"saved memory {item.id}")
            return 0
        if not args.value.isdigit():
            print("error: delete needs a numeric memory ID", file=sys.stderr)
            return 1
        deleted = await app.memory.delete(int(args.value))
        print("deleted" if deleted else "no memory with that ID")
        return 0 if deleted else 1
    finally:
        await app.close()


async def _cmd_tasks(_: argparse.Namespace) -> int:
    app = await NovaApp.create()
    try:
        for task in await app.tasks.list_recent(20):
            when = task.created_at.strftime("%Y-%m-%d %H:%M")
            print(f"{task.id}\t{when}\t{task.state.value}\t{task.request[:60]}")
        return 0
    finally:
        await app.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nova", description="QUADTON NOVA command line")
    commands = parser.add_subparsers(dest="command", required=True)

    ask = commands.add_parser("ask", help="run a task")
    ask.add_argument("request", help="what you want NOVA to do")
    ask.add_argument("--dir", action="append", help="allow file tools in this directory")
    ask.add_argument("--conversation", help="conversation ID to continue (kept in memory)")
    ask.set_defaults(handler=_cmd_ask)

    memory = commands.add_parser("memory", help="inspect and manage stored notes")
    memory.add_argument("action", choices=["list", "add", "delete"])
    memory.add_argument("value", nargs="?", default="", help="note text (add) or ID (delete)")
    memory.add_argument("--kind", choices=KINDS, default="fact")
    memory.set_defaults(handler=_cmd_memory)

    tasks = commands.add_parser("tasks", help="show recent tasks")
    tasks.set_defaults(handler=_cmd_tasks)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return asyncio.run(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
