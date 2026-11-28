"""File tools restricted to configured workspace directories.

Name-based protection keeps files that usually hold secrets (.env, private keys) unreadable
and unwritable. It does not inspect file contents.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

from nova.tools.base import Param, Risk, Tool, ToolResult

MAX_READ_BYTES = 100_000
MAX_WRITE_BYTES = 1_000_000
MAX_LIST_ENTRIES = 200

_SAFE_ENV_SUFFIXES = {".env.example", ".env.sample", ".env.template"}
_SENSITIVE_NAMES = {
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "credentials",
    "credentials.json",
    ".netrc",
    ".pgpass",
}
_SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}


class ToolError(Exception):
    """A tool failure whose message is safe to show to the model and the user."""


def is_sensitive(path: Path) -> bool:
    name = path.name.lower()
    if name == ".env" or (name.startswith(".env.") and name not in _SAFE_ENV_SUFFIXES):
        return True
    return name in _SENSITIVE_NAMES or path.suffix.lower() in _SENSITIVE_SUFFIXES


class PathPolicy:
    """Resolves user-supplied paths and refuses anything outside the allowed directories."""

    def __init__(self, roots: Sequence[Path]) -> None:
        self._roots = tuple(Path(root).expanduser().resolve() for root in roots)

    @property
    def roots(self) -> tuple[Path, ...]:
        return self._roots

    def resolve(self, raw: str) -> Path:
        if not self._roots:
            raise ToolError("no workspace directories are configured; set NOVA_WORKSPACE_DIRS")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = self._roots[0] / path
        resolved = path.resolve()  # follows symlinks, so a link out of the workspace is caught
        if not any(resolved.is_relative_to(root) for root in self._roots):
            raise ToolError("path is outside the allowed workspace directories")
        return resolved


async def _run(work: Callable[[], ToolResult]) -> ToolResult:
    try:
        return await asyncio.to_thread(work)
    except ToolError as exc:
        return ToolResult(False, f"error: {exc}")
    except OSError as exc:
        return ToolResult(False, f"error: file system error ({type(exc).__name__})")


def _list_directory(policy: PathPolicy, raw: str) -> ToolResult:
    path = policy.resolve(raw)
    if not path.is_dir():
        raise ToolError("not a directory")
    entries = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    if not entries:
        return ToolResult(True, "(empty directory)")
    lines = []
    for entry in entries[:MAX_LIST_ENTRIES]:
        if entry.is_dir():
            lines.append(f"[dir]  {entry.name}")
            continue
        try:
            lines.append(f"[file] {entry.name} ({entry.stat().st_size} bytes)")
        except OSError:
            lines.append(f"[file] {entry.name}")
    if len(entries) > MAX_LIST_ENTRIES:
        lines.append(f"... {len(entries) - MAX_LIST_ENTRIES} more entries not shown")
    return ToolResult(True, "\n".join(lines))


def _read_file(policy: PathPolicy, raw: str) -> ToolResult:
    path = policy.resolve(raw)
    if is_sensitive(path):
        raise ToolError("reading this file is not allowed because it may contain secrets")
    if not path.is_file():
        raise ToolError("not a file")
    with path.open("rb") as handle:
        data = handle.read(MAX_READ_BYTES + 1)
    if b"\x00" in data[:8000]:
        raise ToolError("file looks binary and was not read")
    text = data[:MAX_READ_BYTES].decode("utf-8", errors="replace")
    if len(data) > MAX_READ_BYTES:
        text += f"\n[truncated at {MAX_READ_BYTES} bytes]"
    return ToolResult(True, text)


def _write_file(policy: PathPolicy, raw: str, content: str) -> ToolResult:
    path = policy.resolve(raw)
    if is_sensitive(path):
        raise ToolError("writing this file is not allowed because it may contain secrets")
    payload = content.encode("utf-8")
    if len(payload) > MAX_WRITE_BYTES:
        raise ToolError(f"content is larger than {MAX_WRITE_BYTES} bytes")
    if path.exists() and not path.is_file():
        raise ToolError("target exists and is not a file")

    path.parent.mkdir(parents=True, exist_ok=True)
    backup_note = ""
    if path.exists():
        backup = path.with_name(path.name + ".nova-bak")
        shutil.copy2(path, backup)
        backup_note = f"; previous version saved as {backup.name}"

    temp = path.with_name(f".{path.name}.nova-tmp")
    try:
        temp.write_bytes(payload)
        os.replace(temp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            temp.unlink()
        raise

    # Postcondition: read the file back and compare with what was meant to be written.
    verified = path.read_bytes() == payload
    if verified:
        return ToolResult(True, f"wrote {len(payload)} bytes to {path}{backup_note}", True)
    return ToolResult(True, f"wrote {path} but the read-back content did not match", False)


def filesystem_tools(policy: PathPolicy) -> list[Tool]:
    """Build list_directory, read_file (read) and write_file (write, needs approval)."""

    async def list_directory(args: dict) -> ToolResult:
        return await _run(lambda: _list_directory(policy, args["path"]))

    async def read_file(args: dict) -> ToolResult:
        return await _run(lambda: _read_file(policy, args["path"]))

    async def write_file(args: dict) -> ToolResult:
        return await _run(lambda: _write_file(policy, args["path"], args["content"]))

    path_help = "Path inside the workspace. Relative paths start at the first workspace directory."
    return [
        Tool(
            "list_directory",
            "List the files and folders in a workspace directory.",
            (Param("path", "string", path_help),),
            Risk.READ,
            list_directory,
        ),
        Tool(
            "read_file",
            "Read a text file from the workspace (first 100 KB).",
            (Param("path", "string", path_help),),
            Risk.READ,
            read_file,
        ),
        Tool(
            "write_file",
            "Create or overwrite a text file in the workspace. Needs user approval. "
            "An existing file is backed up as <name>.nova-bak first.",
            (
                Param("path", "string", path_help),
                Param("content", "string", "The complete new content of the file."),
            ),
            Risk.WRITE,
            write_file,
        ),
    ]
