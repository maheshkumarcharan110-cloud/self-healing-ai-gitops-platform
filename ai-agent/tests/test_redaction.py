"""Redaction tests."""

from __future__ import annotations

from src.diagnosis.redaction import (
    redact_evidence_payload,
    redact_mapping,
    redact_text,
)


def test_redacts_common_tokens() -> None:
    text = (
        "token=ghp_abcdefghijklmnopqrstuvwxyz0123456789 "
        "key AKIAIOSFODNN7EXAMPLE password=hunter2 bearer abcdefghijklmnopqrstuvwxyz"
    )
    redacted, count = redact_text(text)
    assert "ghp_" not in redacted
    assert "AKIAIOSFODNN7EXAMPLE" not in redacted
    assert "hunter2" not in redacted
    assert "abcdefghijklmnopqrstuvwxyz" not in redacted
    assert count >= 4


def test_redacts_private_key_block() -> None:
    text = "-----BEGIN RSA PRIVATE KEY-----\nsecret\n-----END RSA PRIVATE KEY-----"
    redacted, count = redact_text(text)
    assert "secret" not in redacted
    assert count == 1


def test_redacts_nested_evidence() -> None:
    payload = {"logs": ["Authorization: Bearer supersecrettoken123456"], "count": 1}
    redacted, count = redact_evidence_payload(payload)
    assert count >= 1
    assert "supersecrettoken" not in str(redacted)


def test_redacts_sensitive_mapping_keys() -> None:
    redacted, count = redact_mapping({"DB_PASSWORD": "x", "GITHUB_TOKEN": "y", "SAFE": "z"})
    assert redacted["DB_PASSWORD"] == "[REDACTED]"
    assert redacted["GITHUB_TOKEN"] == "[REDACTED]"
    assert redacted["SAFE"] == "z"
    assert count == 2
