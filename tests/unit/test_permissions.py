from nova.core.permissions import Decision, PermissionPolicy
from nova.tools.base import Risk, Tool, ToolResult


async def _noop(args):
    return ToolResult(True, "")


def _tool(name: str, risk: Risk) -> Tool:
    return Tool(name, "d", (), risk, _noop)


def test_default_decisions_by_risk():
    policy = PermissionPolicy()
    assert policy.decide(_tool("a", Risk.READ)) is Decision.ALLOW
    assert policy.decide(_tool("b", Risk.WRITE)) is Decision.ASK
    assert policy.decide(_tool("c", Risk.EXECUTE)) is Decision.DENY


def test_unknown_tool_is_denied():
    assert PermissionPolicy().decide(None) is Decision.DENY


def test_unlisted_risk_level_is_denied():
    policy = PermissionPolicy(rules={Risk.READ: Decision.ALLOW})
    assert policy.decide(_tool("w", Risk.WRITE)) is Decision.DENY


def test_tool_override_beats_risk_rule():
    policy = PermissionPolicy(tool_overrides={"w": Decision.ALLOW, "r": Decision.DENY})
    assert policy.decide(_tool("w", Risk.WRITE)) is Decision.ALLOW
    assert policy.decide(_tool("r", Risk.READ)) is Decision.DENY
