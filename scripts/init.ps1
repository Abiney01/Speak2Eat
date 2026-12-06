$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

Write-Host "==> 1. Checking .env (development profile)..."
if (-not (Test-Path ".env")) {
    Copy-Item ".env.development.example" ".env"
    Write-Host "    Created .env from .env.development.example (fill in OPENAI_API_KEY, OPENAI_CHAT_MODEL, TOKEN_ENCRYPTION_KEY)."
} else {
    Write-Host "    .env already exists, skipping."
}

Write-Host "==> 2. Starting Docker Compose infrastructure..."
docker compose up -d
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> 3. Waiting for PostgreSQL and enabling pgvector..."
do {
    Start-Sleep -Seconds 1
    docker compose exec -T db pg_isready -U app -d voicefood *> $null
} while ($LASTEXITCODE -ne 0)

docker compose exec -T db psql -U app -d voicefood -c "CREATE EXTENSION IF NOT EXISTS vector;"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> 4. Installing backend dependencies and pushing Prisma schema..."
Push-Location "backend"
try {
    if (-not $env:DATABASE_URL) {
        $dbLine = Get-Content "..\.env" | Where-Object { $_ -match "^DATABASE_URL=" } | Select-Object -First 1
        if ($dbLine) { $env:DATABASE_URL = $dbLine.Split("=", 2)[1].Trim() }
    }
    uv sync
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    uv run prisma generate
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    uv run prisma db push
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

docker compose exec -T db psql -U app -d voicefood -c "CREATE INDEX IF NOT EXISTS ix_dish_embeddings_embedding_hnsw ON dish_embeddings USING hnsw (embedding vector_cosine_ops);"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$checkSql = @"
DO `$`$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_order_items_quantity_positive' AND conrelid = 'order_items'::regclass) THEN
    ALTER TABLE order_items ADD CONSTRAINT chk_order_items_quantity_positive CHECK (quantity > 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_order_items_price_paise_nonneg' AND conrelid = 'order_items'::regclass) THEN
    ALTER TABLE order_items ADD CONSTRAINT chk_order_items_price_paise_nonneg CHECK (price_paise >= 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_orders_total_paise_nonneg' AND conrelid = 'orders'::regclass) THEN
    ALTER TABLE orders ADD CONSTRAINT chk_orders_total_paise_nonneg CHECK (total_paise >= 0);
  END IF;
END `$`$;
"@
docker compose exec -T db psql -U app -d voicefood -c $checkSql
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> 5. Installing voice agent dependencies..."
Push-Location "agent"
try {
    uv sync
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host "==> 6. Installing frontend dependencies..."
Push-Location "frontend"
try {
    npm.cmd install
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "Done! Next steps:"
Write-Host "  1. Edit .env and set OPENAI_API_KEY, OPENAI_CHAT_MODEL, and TOKEN_ENCRYPTION_KEY."
Write-Host "  2. Run backend : cd backend; uv run uvicorn app.main:app --reload"
Write-Host "  3. Run agent   : cd agent; uv run python agent.py download-files; uv run python agent.py dev"
Write-Host "  4. Run frontend: cd frontend; npm run dev"
