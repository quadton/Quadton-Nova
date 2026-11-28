import pytest

from nova.tools.base import Param, Risk, Tool, ToolArgumentError, ToolRegistry, ToolResult


async def _noop(args):
    return ToolResult(True, "")


def _tool(risk: Risk = Risk.READ) -> Tool:
    params = (
        Param("path", "string", "a path"),
        Param("limit", "integer", "a limit", required=False),
        Param("flag", "boolean", "a flag", required=False),
    )
    return Tool("t", "desc", params, risk, _noop)


def test_validate_accepts_valid_arguments():
    assert _tool().validate({"path": "a", "limit": 3, "flag": True}) == {
        "path": "a",
        "limit": 3,
        "flag": True,
    }


def test_validate_allows_missing_optional_arguments():
    assert _tool().validate({"path": "a"}) == {"path": "a"}


def test_validate_rejects_missing_required_argument():
    with pytest.raises(ToolArgumentError, match="missing required argument: path"):
        _tool().validate({})


def test_validate_rejects_unknown_arguments():
    with pytest.raises(ToolArgumentError, match="unknown argument"):
        _tool().validate({"path": "a", "extra": 1})


def test_validate_rejects_wrong_types():
    with pytest.raises(ToolArgumentError):
        _tool().validate({"path": 5})
    with pytest.raises(ToolArgumentError):
        _tool().validate({"path": "a", "limit": "3"})


def test_validate_does_not_accept_bool_as_integer():
    with pytest.raises(ToolArgumentError):
        _tool().validate({"path": "a", "limit": True})


def test_json_schema_lists_properties_and_required():
    schema = _tool().json_schema()
    assert schema["type"] == "object"
    assert set(schema["properties"]) == {"path", "limit", "flag"}
    assert schema["required"] == ["path"]
    assert schema["additionalProperties"] is False


def test_json_schema_omits_required_when_nothing_is_required():
    tool = Tool("t", "d", (Param("x", "string", "x", required=False),), Risk.READ, _noop)
    assert "required" not in tool.json_schema()


def test_mutating_follows_risk():
    assert not _tool(Risk.READ).mutating
    assert _tool(Risk.WRITE).mutating
    assert _tool(Risk.EXECUTE).mutating


def test_registry_rejects_duplicates_and_returns_none_for_unknown():
    registry = ToolRegistry()
    registry.register(_tool())
    with pytest.raises(ValueError):
        registry.register(_tool())
    assert registry.get("t") is not None
    assert registry.get("missing") is None
    assert [t.name for t in registry.all()] == ["t"]
