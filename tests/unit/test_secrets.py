from nova.security import REDACTED, contains_secret, redact_secrets

SAMPLES = [
    "my key is sk-abcdefghijklmnopqrstuvwx",
    "sk-ant-api03-abcdefghijklmnopqrstuv_wxyz",
    "AKIAABCDEFGHIJKLMNOP",
    "ghp_" + "a" * 36,
    "AIza" + "b" * 35,
    "xoxb-1234567890-abcdefghij",
    "-----BEGIN RSA PRIVATE KEY-----\nMIIEabc\n-----END RSA PRIVATE KEY-----",
    "password = correcthorsebattery",
    "API_KEY: abcdef123456",
]


def test_known_secret_formats_are_detected_and_redacted():
    for sample in SAMPLES:
        assert contains_secret(sample), sample
        assert REDACTED in redact_secrets(sample), sample


def test_private_key_body_is_redacted():
    text = "-----BEGIN PRIVATE KEY-----\nSECRETBODY\n-----END PRIVATE KEY-----\nafter"
    redacted = redact_secrets(text)
    assert "SECRETBODY" not in redacted
    assert redacted.endswith("after")


def test_ordinary_text_is_left_alone():
    for text in ("I like tea in the morning", "the desk-lamp-organizer-for-everything"):
        assert not contains_secret(text)
        assert redact_secrets(text) == text


def test_surrounding_text_survives_redaction():
    assert redact_secrets("use sk-abcdefghijklmnopqrstuvwx now") == f"use {REDACTED} now"
