#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> 1. Checking .env (development profile)..."
if [ ! -f .env ]; then
  cp .env.development.example .env
  echo "    Created .env from .env.development.example (fill in OPENAI_API_KEY, OPENAI_CHAT_MODEL, TOKEN_ENCRYPTION_KEY)."
else
  echo "    .env already exists, skipping."
fi

echo "==> 2. Starting Docker Compose infrastructure..."
docker compose up -d

echo "==> 3. Waiting for PostgreSQL and enabling pgvector..."
until docker compose exec -T db pg_isready -U app -d voicefood >/dev/null 2>&1; do
  sleep 1
done
docker compose exec -T db psql -U app -d voicefood -c "CREATE EXTENSION IF NOT EXISTS vector;"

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
docker compose exec -T db psql -U app -d voicefood -c \
  "CREATE INDEX IF NOT EXISTS ix_dish_embeddings_embedding_hnsw ON dish_embeddings USING hnsw (embedding vector_cosine_ops);"
docker compose exec -T db psql -U app -d voicefood -c "
DO \$\$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_order_items_quantity_positive' AND conrelid = 'order_items'::regclass) THEN
    ALTER TABLE order_items ADD CONSTRAINT chk_order_items_quantity_positive CHECK (quantity > 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_order_items_price_paise_nonneg' AND conrelid = 'order_items'::regclass) THEN
    ALTER TABLE order_items ADD CONSTRAINT chk_order_items_price_paise_nonneg CHECK (price_paise >= 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_orders_total_paise_nonneg' AND conrelid = 'orders'::regclass) THEN
    ALTER TABLE orders ADD CONSTRAINT chk_orders_total_paise_nonneg CHECK (total_paise >= 0);
  END IF;
END \$\$;
"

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
