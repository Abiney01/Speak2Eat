#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="$ROOT_DIR/scripts/check_env.py"

if command -v python3 >/dev/null 2>&1; then
  exec python3 "$SCRIPT" "$@"
elif command -v python >/dev/null 2>&1; then
  exec python "$SCRIPT" "$@"
elif command -v uv >/dev/null 2>&1; then
  exec uv run --directory "$ROOT_DIR/backend" python "$SCRIPT" "$@"
else
  echo "Python or uv is required to run check-env." >&2
  exit 1
fi
