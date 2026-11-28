"""Permission policy: decides whether a tool call is allowed, needs approval, or is refused."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from nova.tools.base import Risk, Tool


class Decision(StrEnum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


def _default_rules() -> dict[Risk, Decision]:
    # Reading is allowed (file tools still enforce workspace limits). Changes need approval.
    # Execution stays denied until sandboxed execution exists.
    return {Risk.READ: Decision.ALLOW, Risk.WRITE: Decision.ASK, Risk.EXECUTE: Decision.DENY}


@dataclass(frozen=True, slots=True)
class PermissionPolicy:
    """Deny by default: an unknown tool or an unlisted risk level is refused.

    This runs in code, outside the model's control. A tool-specific override beats the rule
    for its risk level.
    """

    rules: Mapping[Risk, Decision] = field(default_factory=_default_rules)
    tool_overrides: Mapping[str, Decision] = field(default_factory=dict)

    def decide(self, tool: Tool | None) -> Decision:
        if tool is None:
            return Decision.DENY
        if tool.name in self.tool_overrides:
            return self.tool_overrides[tool.name]
        return self.rules.get(tool.risk, Decision.DENY)
