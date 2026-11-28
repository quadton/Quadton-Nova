"""Best-effort detection and redaction of secrets in text.

Pattern based, so it catches common key formats but cannot recognise every secret. It is a
safety net for memory and logs, not a substitute for keeping secrets out of prompts.
"""

from __future__ import annotations

import re

REDACTED = "[REDACTED]"

_PATTERNS = (
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)"
    ),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"(?i)\b(?:api[_-]?key|secret|password|passwd|token)\b\s*[:=]\s*\S{8,}"),
)


def contains_secret(text: str) -> bool:
    """Return True if ``text`` matches a known secret pattern."""
    return any(pattern.search(text) for pattern in _PATTERNS)


def redact_secrets(text: str) -> str:
    """Replace anything matching a known secret pattern with ``[REDACTED]``."""
    for pattern in _PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text
