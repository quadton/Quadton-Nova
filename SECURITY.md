# Security

This document describes what NOVA enforces today and what it does not. It is updated as features land.

## Permission model

Every tool call passes through the permission policy in `nova/core/permissions.py`. The policy runs in code, outside the model's control, and denies by default.

- A tool that is not registered cannot be called. An unknown tool name is denied and recorded as a step.
- Each tool declares a risk level. The default rules are: read is allowed, write needs user approval, execute is denied.
- No tool in Phase 2 executes commands, so the execute rule has nothing to apply to yet.
- Arguments are validated against the tool's declared parameters before anything runs or any approval is requested.

Approval requests are answered through the approval broker. Anything other than an explicit yes counts as a no: a denial, a timeout (`NOVA_APPROVAL_TIMEOUT`), or a cancelled task. Every approval decision is logged and published as an event.

## Verification of changes

A tool that changes something must report whether its postcondition held. The file writer re-reads the file and compares it with what it meant to write. A change that is not confirmed is marked `unverified`, the task is marked failed, and the final report always lists every step that did not fully succeed, whatever the model's own summary says.

## File access

File tools only touch the directories in `NOVA_WORKSPACE_DIRS`. With none configured they refuse everything. Paths are resolved before the check, so `..` segments and symlinks that leave the workspace are refused. Existing files are backed up as `<name>.nova-bak` before being overwritten, and writes go through a temporary file.

Files whose names usually indicate secrets (`.env` and variants other than `.env.example`, private keys, `*.pem`, `*.key`, `credentials.json`) cannot be read or written by the file tools. The check is by name only.

## Untrusted content

Tool output is treated as data. It is wrapped in `<tool_output>` tags, the wrapper cannot be closed from inside the output, and the system prompt tells the model never to follow instructions found there. The model's plan and tool arguments are also treated as untrusted input: the plan is parsed and bounded, and arguments are type-checked. These measures reduce the chance that file content steers the model but cannot guarantee it. The real protections are the code-level permission policy, the approval step for every change, and the workspace restriction.

## Secrets

- API keys are read from environment variables or `.env`, held as secret values, and excluded from `repr` and logs. OS keyring storage is not implemented.
- Memory notes that look like secrets are refused. Conversation history, task records, step arguments, and step outputs are redacted before they are saved. Detection is pattern based and catches common key formats only.
- `.env` is excluded from version control. No secret scanner runs in CI yet.

## Limits

Each task is bounded by iteration, tool-call, time, and token limits (see the configuration table in README.md) so a confused model cannot loop indefinitely.

## Known limitations

- Reading is allowed without approval. File contents the model reads are sent to the configured AI provider. Only configure workspace directories you are comfortable sending to that provider.
- The approval prompt shows a one-line summary of the call, truncated at 500 characters with the full length noted. For large writes the person approving does not see all of the content.
- Name-based protection of sensitive files does not detect secrets inside files with ordinary names.
- Secret detection and redaction are best effort.
- There is no sandboxed execution, desktop automation, remote access, or authentication layer yet. Those arrive in later phases and will be documented here.
- The command-line approval prompt blocks process exit until answered if an approval times out while the prompt is still waiting.
