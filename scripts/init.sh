#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

ENSURE_SECRETS=false
if [ "${1:-}" = "--ensure-secrets" ]; then
  ENSURE_SECRETS=true
fi

run_ensure_secrets() {
  local skip_backup="${1:-false}"
  local -a args=()
  if [ "$skip_backup" = "true" ]; then
    args+=("--skip-backup")
  fi
  if command -v uv >/dev/null 2>&1; then
    uv run --no-project python "$ROOT_DIR/scripts/ensure_secrets.py" "${args[@]}"
  elif command -v python3 >/dev/null 2>&1; then
    python3 "$ROOT_DIR/scripts/ensure_secrets.py" "${args[@]}"
  else
    echo "Error: uv or python3 is required to generate cryptographic secrets." >&2
    exit 1
  fi
}

echo "==> 1. Checking .env (development profile)..."
if [ ! -f .env ]; then
  cp .env.development.example .env
  run_ensure_secrets "true"
  if [ "$ENSURE_SECRETS" = true ]; then
    echo "    Created .env and populated generated secrets."
    exit 0
  fi
  echo "    Created .env from .env.development.example (fill in OPENAI_API_KEY, OPENAI_CHAT_MODEL, TOKEN_ENCRYPTION_KEY)."
else
  if [ "$ENSURE_SECRETS" = true ]; then
    run_ensure_secrets "false"
    exit 0
  fi
  echo "    .env already exists, skipping."
fi

echo "==> 2. Starting Docker Compose infrastructure..."
docker compose up -d

echo "==> 3. Waiting for PostgreSQL and enabling pgvector..."
until docker compose exec -T db pg_isready -U app -d voicefood >/dev/null 2>&1; do
  sleep 1
done
docker compose exec -T db psql -U app -d voicefood -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS vector;"

echo "==> 4. Installing backend dependencies and pushing Prisma schema..."
(
  cd backend
  set -a
  # shellcheck disable=SC1091
  source ../.env
  set +a
  uv sync
  uv run prisma generate
  uv run prisma db push
)
docker compose exec -T db psql -U app -d voicefood -v ON_ERROR_STOP=1 < "$ROOT_DIR/scripts/db_constraints.sql"

echo "==> 5. Installing voice agent dependencies..."
(
  cd agent
  uv sync
)

echo "==> 6. Installing frontend dependencies..."
(
  cd frontend
  npm install
)

echo ""
echo "Done! Next steps:"
echo "  1. Edit .env and set OPENAI_API_KEY, OPENAI_CHAT_MODEL, and TOKEN_ENCRYPTION_KEY."
echo "  2. Run backend : cd backend && uv run uvicorn app.main:app --reload"
echo "  3. Run agent   : cd agent && uv run python agent.py download-files && uv run python agent.py dev"
echo "  4. Run frontend: cd frontend && npm run dev"
