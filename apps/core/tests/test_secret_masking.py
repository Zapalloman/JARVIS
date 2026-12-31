"""Secret masking for text read from the screen (irreversible, unlike PII)."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_core.redact.secrets import MASK, env_secret_values, mask_secrets


@pytest.mark.parametrize(
    "secret",
    [
        "sk-proj-AbCdEfGhIjKlMnOpQrStUvWx",
        "sk-ant-api03-AbCdEfGhIjKlMnOpQrSt",
        "sk-or-v1-0123456789abcdef0123456789abcdef",
        "ghp_0123456789abcdefghijABCDEFGHIJ",
        "github_pat_11ABCDEFG0123456789_abcdefghij",
        "xoxb-1234567890-abcdefghijkl",
        "AKIAIOSFODNN7EXAMPLE",
        "AIzaSyA-0123456789abcdefghijklmnopqrstu",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
    ],
)
def test_known_token_formats_masked(secret: str) -> None:
    masked, count = mask_secrets(f"valor: {secret} fin")
    assert secret not in masked
    assert count >= 1
    assert masked.endswith(" fin")


@pytest.mark.parametrize(
    ("line", "kept"),
    [
        ("export OPENAI_API_KEY=abc123xyz", "export OPENAI_API_KEY="),
        ('DB_PASSWORD="hunter2 with space"', "DB_PASSWORD="),
        ("client_secret: s3cr3tvalue", "client_secret: "),
        ("MY_TOKEN='quoted-value'", "MY_TOKEN="),
    ],
)
def test_secret_assignments_masked(line: str, kept: str) -> None:
    masked, count = mask_secrets(line)
    assert masked == kept + MASK
    assert count == 1


def test_bearer_and_private_key_masked() -> None:
    text = (
        "Authorization: Bearer abcdefghijklmnop.qrstuvwx\n"
        "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAA\n"
        "-----END OPENSSH PRIVATE KEY-----\nlisto"
    )
    masked, count = mask_secrets(text)
    assert "abcdefghijklmnop" not in masked
    assert "b3BlbnNzaC1rZXktdjEAAAA" not in masked
    assert masked.endswith("listo")
    assert count == 2


def test_normal_text_untouched() -> None:
    text = 'AXTextArea = "git commit -m fix" PATH=/usr/bin sha 3b6c7c6 keyboard shortcuts'
    assert mask_secrets(text) == (text, 0)


def test_env_values_masked_and_filtered(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "# comment\nOPENROUTER_API_KEY=synthetic-openrouter-value\n"
        "JARVIS_DESKTOP_ENABLED=true\nJARVIS_WORKSPACE=/Users/x/JarvisWorkspace\n"
        "SHORT=abc\nDB_URL=https://user:pw@db.example/x\n"
    )
    values = env_secret_values(env)
    assert values == ["https://user:pw@db.example/x", "synthetic-openrouter-value"]
    masked, count = mask_secrets("$ cat log\nsynthetic-openrouter-value\n", values)
    assert "synthetic-openrouter-value" not in masked
    assert count == 1


def test_already_masked_assignment_counted_once(tmp_path: Path) -> None:
    masked, count = mask_secrets("OPENCODE_API_KEY=supersecretvalue1", ["supersecretvalue1"])
    assert masked == f"OPENCODE_API_KEY={MASK}"
    assert count == 1


def test_missing_env_file(tmp_path: Path) -> None:
    assert env_secret_values(tmp_path / "nope") == []
