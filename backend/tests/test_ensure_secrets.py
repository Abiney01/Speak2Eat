"""Hermetic tests for scripts/ensure_secrets.py."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "backend"))

import ensure_secrets

from app.env import agent_internal_secret_failures


def test_ensure_secrets_preserves_crlf_comments_and_other_lines(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Fixture with CRLF, comments, blank lines, quoted-empty, duplicate key, and no trailing newline."""
    env_file = tmp_path / ".env"
    original_lines = [
        b"# Top comment\r\n",
        b"OPENAI_API_KEY=sk-test-123\r\n",
        b"\r\n",
        b'AGENT_INTERNAL_SECRET="non-empty-first"\r\n',
        b'AGENT_INTERNAL_SECRET=""\r\n',
        b"TRAILING_KEY=keep-me",
    ]
    env_file.write_bytes(b"".join(original_lines))

    changed = ensure_secrets.ensure_secrets(env_file)
    assert changed == ["AGENT_INTERNAL_SECRET"]
    out = capsys.readouterr()
    assert "Duplicate keys found for: AGENT_INTERNAL_SECRET" in out.out

    updated_lines = env_file.read_bytes().splitlines(keepends=True)
    assert len(updated_lines) == len(original_lines)
    # Every other line stays byte-identical
    for idx in (0, 1, 2, 3, 5):
        assert updated_lines[idx] == original_lines[idx]
    assert updated_lines[4].endswith(b"\r\n")

    # Generated value >= 32 chars, passes agent_internal_secret_failures, never printed
    new_val = updated_lines[4].decode("utf-8").split("=", 1)[1].strip()
    assert len(new_val) >= 32
    assert agent_internal_secret_failures(new_val, "other-livekit-secret") == []
    assert new_val not in out.out
    assert new_val not in out.err

    # Second run is idempotent
    capsys.readouterr()
    changed2 = ensure_secrets.ensure_secrets(env_file)
    assert changed2 == []
    assert env_file.read_bytes().splitlines(keepends=True) == updated_lines


def test_ensure_secrets_never_overwrites_non_empty_or_placeholder(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Non-empty values including change-me are never overwritten and never printed."""
    env_file = tmp_path / ".env"
    raw = b"AGENT_INTERNAL_SECRET=change-me\nOTHER=1\n"
    env_file.write_bytes(raw)

    changed = ensure_secrets.ensure_secrets(env_file)
    assert changed == []
    assert env_file.read_bytes() == raw
    out = capsys.readouterr()
    assert "AGENT_INTERNAL_SECRET" in out.out
    assert "change-me" not in out.out
    assert "change-me" not in out.err


def test_ensure_secrets_backup_permissions_and_retention(tmp_path: Path) -> None:
    """Verify timestamped backups, owner-only mode where supported, and max 3 retention."""
    env_file = tmp_path / ".env"
    for i in range(5):
        env_file.write_bytes(f"EXISTING=val{i}\n".encode())
        ensure_secrets.ensure_secrets(env_file)

    backups = sorted(p for p in tmp_path.iterdir() if p.name.startswith(".env.bak."))
    assert len(backups) == 3
    if os.name != "nt":
        for bak in backups:
            assert (bak.stat().st_mode & 0o777) == 0o600


def test_ensure_secrets_runs_from_different_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Running ensure_secrets.py from another directory targets the explicit/repo path, not cwd."""
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "sub" / ".env"
    target.parent.mkdir()
    target.write_bytes(b"FOO=bar")
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "ensure_secrets.py"), "--file", str(target)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert b"AGENT_INTERNAL_SECRET=" in target.read_bytes()
    assert ensure_secrets.DEFAULT_ENV_PATH == REPO_ROOT / ".env"
