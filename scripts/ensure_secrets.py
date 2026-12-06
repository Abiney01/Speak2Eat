"""Populate missing generated secrets in an existing or newly copied .env file.

Standard library only. Reads and writes raw bytes so unrelated lines, line
endings, encodings, and trailing newlines are preserved byte-for-byte.

Usage:
    uv run python scripts/ensure_secrets.py --dry-run
    uv run python scripts/ensure_secrets.py
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path

MANAGED_SECRETS: tuple[str, ...] = ("AGENT_INTERNAL_SECRET",)
MAX_BACKUPS = 3


def _parse_env_value(raw: bytes) -> str:
    """Strip whitespace and at most one matching pair of surrounding quotes."""
    text = raw.decode("utf-8", errors="replace").strip()
    if len(text) >= 2 and ((text[0] == '"' and text[-1] == '"') or (text[0] == "'" and text[-1] == "'")):
        text = text[1:-1].strip()
    return text


def _split_line_ending(line: bytes) -> tuple[bytes, bytes]:
    if line.endswith(b"\r\n"):
        return line[:-2], b"\r\n"
    if line.endswith(b"\n"):
        return line[:-1], b"\n"
    if line.endswith(b"\r"):
        return line[:-1], b"\r"
    return line, b""


def _dominant_eol(lines: list[bytes]) -> bytes:
    for line in lines:
        if line.endswith(b"\r\n"):
            return b"\r\n"
        if line.endswith(b"\n"):
            return b"\n"
    return b"\n"


def _prune_backups(env_path: Path, max_keep: int = MAX_BACKUPS) -> None:
    prefix = f"{env_path.name}.bak."
    backups = sorted(
        (p for p in env_path.parent.iterdir() if p.is_file() and p.name.startswith(prefix)),
        key=lambda p: p.name,
    )
    while len(backups) > max_keep:
        oldest = backups.pop(0)
        oldest.unlink()


def _write_backup(env_path: Path, raw_bytes: bytes) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    bak_path = env_path.parent / f"{env_path.name}.bak.{stamp}"
    counter = 1
    while bak_path.exists():
        bak_path = env_path.parent / f"{env_path.name}.bak.{stamp}_{counter}"
        counter += 1
    bak_path.write_bytes(raw_bytes)
    try:
        os.chmod(bak_path, 0o600)
    except OSError:
        pass
    _prune_backups(env_path, MAX_BACKUPS)
    return bak_path


def ensure_secrets(
    env_path: Path,
    *,
    dry_run: bool = False,
    skip_backup: bool = False,
) -> list[str]:
    """Ensure MANAGED_SECRETS are non-empty in env_path. Returns list of changed key names."""
    if not env_path.exists():
        raise FileNotFoundError(f"Env file not found: {env_path}")

    original = env_path.read_bytes()
    lines = original.splitlines(keepends=True)
    eol = _dominant_eol(lines)

    actions: list[tuple[str, str, int | None]] = []
    for key in MANAGED_SECRETS:
        key_bytes = key.encode("ascii")
        matches: list[int] = []
        for idx, line in enumerate(lines):
            body, _ = _split_line_ending(line)
            stripped = body.lstrip(b" \t")
            if stripped.startswith(b"#") or b"=" not in stripped:
                continue
            name_part, _ = stripped.split(b"=", 1)
            if name_part.rstrip(b" \t") == key_bytes:
                matches.append(idx)

        if len(matches) > 1:
            print(f"Duplicate keys found for: {key} (evaluating last occurrence only).")

        if not matches:
            actions.append((key, "add", None))
            continue

        last_idx = matches[-1]
        body, _ = _split_line_ending(lines[last_idx])
        _, val_part = body.split(b"=", 1)
        if _parse_env_value(val_part):
            print(f"{key}: already set (non-empty); leaving unchanged.")
        else:
            actions.append((key, "update", last_idx))

    if not actions:
        print("All managed secrets are already set; no changes needed.")
        return []

    changed_keys = [key for key, _, _ in actions]
    if dry_run:
        for key, op, _ in actions:
            print(f"[dry-run] Would {op}: {key}")
        return changed_keys

    if not skip_backup:
        bak_path = _write_backup(env_path, original)
        print(f"Created backup: {bak_path.name}")

    new_lines = list(lines)
    for key, op, target_idx in actions:
        generated = secrets.token_urlsafe(32).encode("ascii")
        if op == "update" and target_idx is not None:
            _, line_eol = _split_line_ending(new_lines[target_idx])
            new_lines[target_idx] = key.encode("ascii") + b"=" + generated + line_eol
        elif op == "add":
            if new_lines and not new_lines[-1].endswith((b"\n", b"\r")):
                new_lines[-1] = new_lines[-1] + eol
            new_lines.append(key.encode("ascii") + b"=" + generated + eol)

    env_path.write_bytes(b"".join(new_lines))
    for key, op, _ in actions:
        verb = "Added" if op == "add" else "Updated"
        print(f"{verb} {key} in {env_path.name} (value not printed).")
    return changed_keys


DEFAULT_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ensure generated secrets exist in .env.")
    parser.add_argument(
        "--file",
        default=str(DEFAULT_ENV_PATH),
        help="Path to .env file (default: <repo-root>/.env).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print planned changes without writing.")
    parser.add_argument(
        "--skip-backup",
        action="store_true",
        help="Skip creating a .env.bak.<timestamp> backup (for freshly copied .env).",
    )
    args = parser.parse_args(argv)
    try:
        ensure_secrets(Path(args.file), dry_run=args.dry_run, skip_backup=args.skip_backup)
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
