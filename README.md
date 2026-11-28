# QUADTON NOVA

Cross-platform AI desktop assistant and autonomous agent system for Windows and Linux. The long-term goal is a personal AI operating environment: assistant, coding agent, desktop automation, file manager, web research, and a visual workflow builder, all behind explicit permission checks.

## Status

Phase 1 (foundation) is verified. Phase 2 (NOVA Core) is implemented and awaiting its first verified run; see [DEVELOPMENT.md](DEVELOPMENT.md) for the exact verification steps and the current state.

What exists:

- Settings (Pydantic) with `NOVA_*` environment overrides, structured logging, async SQLite storage with a schema version guard, and an in-process event bus.
- A provider layer: one OpenAI-compatible adapter (OpenAI, OpenRouter, Gemini, Ollama) and a native Anthropic adapter, selected by settings.
- An orchestrator that plans a request, runs registered tools step by step, enforces a deny-by-default permission policy in code, asks for approval before any change, verifies changes with each tool's own postcondition check, and reports every step that did not fully succeed.
- Three file tools restricted to configured workspace directories: `list_directory`, `read_file`, `write_file`.
- Task state tracking with cancel, pause, resume, iteration, tool-call, time, and token limits. Tasks and their steps are saved to SQLite.
- Persistent memory notes and conversation history, both managed by the user and screened for secrets.
- A command-line interface (`nova`) for trying all of the above before the desktop interface exists.

What does not exist yet: the PySide6 interface, coding agent, web research, file organization features, desktop automation, workflows, and the remote dashboard features. Nothing in this list should be assumed to work.

## Technology stack

Python 3.12+, Pydantic and pydantic-settings, SQLAlchemy 2 (async) with aiosqlite, httpx, pytest, ruff, and GitHub Actions. The dashboard shell uses Next.js, React, and TypeScript. The full planned stack is described in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and is added phase by phase.

## Getting started

### GitHub Codespaces (recommended)

1. Open the repository in a Codespace. The dev container installs Python dependencies and the dashboard shell.
2. Run the checks:

   ```bash
   ruff check .
   pytest
   ```

### Local machine

```bash
python -m venv .venv
source .venv/bin/activate      # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
pytest
```

## Trying NOVA from the command line

Set a provider, a model, and a key, then allow one directory for the file tools:

```bash
export NOVA_PROVIDER=anthropic              # openai, openrouter, gemini, anthropic, or ollama
export NOVA_MODEL=<model name>              # required; NOVA does not choose one for you
export NOVA_ANTHROPIC_API_KEY=<your key>    # NOVA_<PROVIDER>_API_KEY; not needed for ollama

nova ask "list the files here and summarize the README" --dir .
nova ask "create notes.txt containing a shopping list" --dir .   # asks before writing
nova memory add "I prefer short answers" --kind preference
nova memory list
nova tasks
```

Changes always ask first: the prompt shows the tool and its arguments, and anything other than `y` is a no. Without `--dir` or `NOVA_WORKSPACE_DIRS` the file tools refuse every path.

## Configuration

Copy `.env.example` to `.env` to override defaults. All variables are optional except those needed for your chosen provider.

| Variable | Default | Meaning |
| --- | --- | --- |
| `NOVA_ENVIRONMENT` | `development` | `development`, `production`, or `test` |
| `NOVA_DATA_DIR` | per-OS user data dir | Where the database and logs live |
| `NOVA_DATABASE_URL` | SQLite file in the data dir | SQLAlchemy URL override |
| `NOVA_LOG_LEVEL` | `INFO` | `DEBUG` to `CRITICAL` |
| `NOVA_LOG_JSON` | `false` | JSON lines on the console |
| `NOVA_LOG_TO_FILE` | `true` | Write `logs/nova.log` in the data dir |
| `NOVA_PROVIDER` | `openai` | `openai`, `openrouter`, `gemini`, `anthropic`, `ollama` |
| `NOVA_MODEL` | none | Model name; required to run tasks |
| `NOVA_BASE_URL` | provider default | Override the API base URL |
| `NOVA_OPENAI_API_KEY`, `NOVA_OPENROUTER_API_KEY`, `NOVA_GEMINI_API_KEY`, `NOVA_ANTHROPIC_API_KEY` | none | Key for the selected provider |
| `NOVA_TEMPERATURE` | provider default | 0 to 2; unset lets the provider decide |
| `NOVA_MAX_OUTPUT_TOKENS` | `2048` | Maximum tokens per model reply |
| `NOVA_REQUEST_TIMEOUT` | `60` | Seconds per model request |
| `NOVA_WORKSPACE_DIRS` | empty | Directories the file tools may use, separated by `;` on Windows and `:` elsewhere |
| `NOVA_MAX_ITERATIONS` | `12` | Model calls in the tool loop |
| `NOVA_MAX_TOOL_CALLS` | `40` | Tool calls per task |
| `NOVA_TASK_TIMEOUT` | `600` | Seconds per task, including time paused |
| `NOVA_TOOL_TIMEOUT` | `60` | Seconds per tool call |
| `NOVA_MAX_TASK_TOKENS` | `200000` | Input plus output tokens per task |
| `NOVA_APPROVAL_TIMEOUT` | `120` | Seconds to wait for an approval before denying |

The default data directory is `%APPDATA%\quadton-nova` on Windows and `$XDG_DATA_HOME/quadton-nova` (or `~/.local/share/quadton-nova`) on Linux.

API keys are never hardcoded and are hidden from logs and `repr`. They are read from environment variables or `.env`; OS keyring support is not implemented yet.

## Repository layout

```
apps/desktop/      desktop entry point (UI comes later)
apps/dashboard/    Next.js shell for the optional remote dashboard
nova/              application package
  core/            events, tasks, permissions, approvals, planner, orchestrator
  providers/       model providers and the settings-driven factory
  tools/           tool definitions, registry, file tools
  memory/          memory notes and conversation history
  db/              engine, tables, initialization
tests/             unit, integration, platform
docs/              architecture notes
SECURITY.md        permission model and known limitations
```
