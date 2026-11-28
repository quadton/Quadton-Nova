# Development status

## Current phase

Phase 1 (foundation): verified. Tests pass in Codespaces and CI is green on `ubuntu-latest` and `windows-latest`.

Phase 2 (NOVA Core): implemented, awaiting first verified run.

Phase 2 was written in an environment with no network access. What was run there: a syntax check of every file, the repository's line-length and unused-import checks, and 96 of the tests (those that need only the standard library: events, logging, tasks, permissions, approvals, tools, file tools, secrets, plan parsing, and the whole orchestrator suite) through a small pytest stand-in. What was not run: `ruff`, real `pytest`, and every test that needs Pydantic, SQLAlchemy, or httpx (config, database, memory, task repository, providers, provider factory, CLI parser, and the end-to-end database tests). Treat Phase 2 as unverified until the steps below pass.

## Verify Phase 2

1. Update the dev container dependencies: `python -m pip install -e ".[dev]"` (adds httpx and the `nova` command).
2. `ruff check .` then `pytest`. Both must pass. Paste the first failure if either does not.
3. Push and confirm both CI jobs are green.
4. Try it for real with a provider and model of your choice (see "Trying NOVA from the command line" in README.md):
   - `nova ask "list the files here" --dir .` should run `list_directory` and report `Steps: 1 of 1 succeeded.`
   - `nova ask "create notes.txt containing hello" --dir .` must ask for approval. Answer `n` and confirm no file appears. Run it again, answer `y`, and confirm the file exists and the report shows the step succeeded.
   - `nova memory add "I prefer short answers"`, then `nova memory list`, then `nova memory delete <id>`.
   - `nova tasks` should list the tasks above with their final states.
5. Record the results here and tag `phase-2`.

## Completed (pending verification)

Phase 2:

- Provider abstraction: OpenAI-compatible adapter (OpenAI, OpenRouter, Gemini, Ollama) and Anthropic adapter, settings-driven factory, bounded retries.
- Orchestrator with planning, tool loop, deny-by-default permission policy, approval broker, postcondition-based verification, cancel, pause, resume, and iteration, tool-call, time, and token limits.
- Tool registry and three file tools restricted to workspace directories.
- Task state machine with SQLite persistence of tasks and steps.
- Memory notes and conversation history with secret screening.
- `nova` command-line interface.
- Additive schema upgrade from version 1 to 2.
- SECURITY.md.

## In progress

Nothing.

## Outstanding bugs

None known. None could have been observed yet because the database, provider, and CLI code has not run.

## Known limitations

- No migrations beyond the additive rule in `nova/db/session.py`. Any change to an existing table needs Alembic first.
- Limits are in tokens, not money. There is no price table, so no dollar cap.
- The task timeout includes time spent paused and waiting for approval.
- Reading is allowed without approval, and what the model reads is sent to the AI provider. See SECURITY.md.
- The plan is advisory. The model may deviate from it while calling tools; every call is still checked.
- Memory retrieval is keyword matching on the newest 500 notes.
- The task repository rewrites every step on each save. Fine for the 40-call limit; revisit if limits grow.
- API keys come from environment variables or `.env`. No OS keyring support yet.
- PySide6 is not a dependency, and Codespaces has no display to run it.
- The dev container has no Docker-in-Docker. Add it in Phase 3 for sandboxed execution. GitHub's Windows runners cannot run Linux containers, so sandbox integration tests will be Linux-only.
- CI does not build the dashboard. No LICENSE file has been chosen.
- No `gitleaks` or other secret scanner runs in CI yet.

## Next steps

1. Run the verification steps above and fix whatever fails.
2. Add Alembic migrations and a secret scanner in CI.
3. Phase 3, Coding Agent: project exploration, edit and diff tools, Git integration, sandboxed test execution (needs Docker-in-Docker in the dev container). Execute-risk tools stay denied until the sandbox exists.
4. Decide whether to build the dashboard soon, since it is the only interface runnable from an iPad.
