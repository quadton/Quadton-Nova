import os
from pathlib import Path

import pytest

from nova.tools.filesystem import (
    MAX_READ_BYTES,
    MAX_WRITE_BYTES,
    PathPolicy,
    ToolError,
    filesystem_tools,
    is_sensitive,
)


def _tools(root):
    return {tool.name: tool for tool in filesystem_tools(PathPolicy([root]))}


async def _call(tools, name, **arguments):
    return await tools[name].handler(arguments)


def test_policy_without_roots_refuses_everything():
    with pytest.raises(ToolError, match="NOVA_WORKSPACE_DIRS"):
        PathPolicy([]).resolve("anything")


def test_relative_paths_start_at_the_first_root(tmp_path):
    assert PathPolicy([tmp_path]).resolve("a/b.txt") == (tmp_path / "a" / "b.txt").resolve()


def test_paths_outside_the_roots_are_refused(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    policy = PathPolicy([root])
    for raw in ("../escape.txt", str(tmp_path / "other.txt"), "a/../../escape.txt"):
        with pytest.raises(ToolError, match="outside"):
            policy.resolve(raw)


def test_sibling_directory_with_the_same_prefix_is_refused(tmp_path):
    root = tmp_path / "work"
    evil = tmp_path / "work-evil"
    root.mkdir()
    evil.mkdir()
    with pytest.raises(ToolError, match="outside"):
        PathPolicy([root]).resolve(str(evil / "x.txt"))


def test_symlink_pointing_outside_is_refused(tmp_path):
    root = tmp_path / "work"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("x")
    try:
        os.symlink(outside, root / "link", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")
    with pytest.raises(ToolError, match="outside"):
        PathPolicy([root]).resolve("link/secret.txt")


def test_sensitive_names():
    for name in (".env", ".env.local", "id_rsa", "server.pem", "api.key", "credentials.json"):
        assert is_sensitive(Path("/project") / name), name
    for name in (".env.example", "main.py", "README.md"):
        assert not is_sensitive(Path("/project") / name), name


async def test_list_directory_shows_dirs_first_with_sizes(tmp_path):
    (tmp_path / "b.txt").write_text("hello")
    (tmp_path / "sub").mkdir()
    result = await _call(_tools(tmp_path), "list_directory", path=".")
    assert result.ok
    assert result.output.splitlines() == ["[dir]  sub", "[file] b.txt (5 bytes)"]


async def test_list_directory_reports_empty_and_non_directories(tmp_path):
    tools = _tools(tmp_path)
    assert (await _call(tools, "list_directory", path=".")).output == "(empty directory)"
    (tmp_path / "f.txt").write_text("x")
    result = await _call(tools, "list_directory", path="f.txt")
    assert not result.ok
    assert "not a directory" in result.output


async def test_read_file_returns_text(tmp_path):
    (tmp_path / "a.txt").write_text("héllo", encoding="utf-8")
    result = await _call(_tools(tmp_path), "read_file", path="a.txt")
    assert result.ok
    assert result.output == "héllo"


async def test_read_file_truncates_large_files(tmp_path):
    (tmp_path / "big.txt").write_text("a" * (MAX_READ_BYTES + 10))
    result = await _call(_tools(tmp_path), "read_file", path="big.txt")
    assert result.ok
    assert result.output.endswith(f"[truncated at {MAX_READ_BYTES} bytes]")


async def test_read_file_refuses_binary_sensitive_missing_and_outside(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    (root / "blob.bin").write_bytes(b"\x00\x01\x02")
    (root / ".env").write_text("KEY=value")
    (tmp_path / "outside.txt").write_text("x")
    tools = _tools(root)

    assert "binary" in (await _call(tools, "read_file", path="blob.bin")).output
    assert "secrets" in (await _call(tools, "read_file", path=".env")).output
    assert "not a file" in (await _call(tools, "read_file", path="missing.txt")).output
    outside = await _call(tools, "read_file", path=str(tmp_path / "outside.txt"))
    assert not outside.ok
    assert "outside" in outside.output


async def test_read_file_allows_env_example(tmp_path):
    (tmp_path / ".env.example").write_text("KEY=")
    assert (await _call(_tools(tmp_path), "read_file", path=".env.example")).ok


async def test_write_file_creates_and_verifies(tmp_path):
    result = await _call(_tools(tmp_path), "write_file", path="new/dir/a.txt", content="data")
    assert result.ok
    assert result.verified is True
    assert (tmp_path / "new" / "dir" / "a.txt").read_text() == "data"
    assert not list(tmp_path.rglob("*.nova-tmp"))


async def test_write_file_backs_up_the_previous_version(tmp_path):
    target = tmp_path / "a.txt"
    target.write_text("old")
    result = await _call(_tools(tmp_path), "write_file", path="a.txt", content="new")
    assert result.verified is True
    assert "a.txt.nova-bak" in result.output
    assert target.read_text() == "new"
    assert (tmp_path / "a.txt.nova-bak").read_text() == "old"


async def test_write_file_refuses_sensitive_outside_and_oversized(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    tools = _tools(root)

    sensitive = await _call(tools, "write_file", path=".env", content="x")
    assert not sensitive.ok
    assert not (root / ".env").exists()

    outside = await _call(tools, "write_file", path="../evil.txt", content="x")
    assert not outside.ok
    assert not (tmp_path / "evil.txt").exists()

    big = await _call(tools, "write_file", path="big.txt", content="a" * (MAX_WRITE_BYTES + 1))
    assert not big.ok


async def test_write_file_refuses_a_directory_target(tmp_path):
    (tmp_path / "d").mkdir()
    result = await _call(_tools(tmp_path), "write_file", path="d", content="x")
    assert not result.ok
    assert "not a file" in result.output


def test_tool_risk_levels():
    tools = _tools(os.getcwd())
    assert tools["read_file"].mutating is False
    assert tools["list_directory"].mutating is False
    assert tools["write_file"].mutating is True
