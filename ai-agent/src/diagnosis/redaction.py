"""Redaction of secrets before evidence is persisted or sent to an LLM.

This is defence in depth.  Collectors should never request Secret objects, and
the agent's RBAC deliberately omits access to Kubernetes Secrets.
"""

from __future__ import annotations

import re

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\bASIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        "[REDACTED_JWT]",
    ),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/-]{16,}=*"), r"\1 [REDACTED_TOKEN]"),
    (
        re.compile(
            r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|client[_-]?secret)\b\s*[:=]\s*(\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\1=[REDACTED]",
    ),
    (re.compile(r"(?i)(authorization:\s*)[^\s]+"), r"\1[REDACTED]"),
    (re.compile(r"postgres(?:ql)?://[^:\s]+:[^@\s]+@"), "postgres://[REDACTED]@"),
    (re.compile(r"mysql://[^:\s]+:[^@\s]+@"), "mysql://[REDACTED]@"),
]

_SENSITIVE_ENV_KEYS = re.compile(r"(?i)^(.*(password|secret|token|key|credential|auth).*)$")


def redact_text(text: str) -> tuple[str, int]:
    """Return redacted text and the number of substitutions performed."""
    count = 0
    result = text
    for pattern, replacement in _PATTERNS:
        result, n = pattern.subn(replacement, result)
        count += n
    return result, count


def redact_mapping(data: dict[str, object]) -> tuple[dict[str, object], int]:
    """Redact sensitive-looking keys in a flat mapping (e.g. env vars)."""
    redacted: dict[str, object] = {}
    count = 0
    for key, value in data.items():
        if _SENSITIVE_ENV_KEYS.match(key):
            redacted[key] = "[REDACTED]"
            count += 1
        elif isinstance(value, str):
            new_value, n = redact_text(value)
            redacted[key] = new_value
            count += n
        else:
            redacted[key] = value
    return redacted, count


def redact_evidence_payload(payload: object) -> tuple[object, int]:
    """Recursively redact strings inside JSON-like evidence."""
    if isinstance(payload, str):
        return redact_text(payload)
    if isinstance(payload, dict):
        total = 0
        out: dict[str, object] = {}
        for key, value in payload.items():
            new_value, n = redact_evidence_payload(value)
            out[str(key)] = new_value
            total += n
        return out, total
    if isinstance(payload, list):
        total = 0
        items = []
        for value in payload:
            new_value, n = redact_evidence_payload(value)
            items.append(new_value)
            total += n
        return items, total
    return payload, 0
