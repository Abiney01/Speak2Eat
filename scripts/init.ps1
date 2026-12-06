param(
    [switch]$EnsureSecrets
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

function Invoke-EnsureSecrets {
    param([switch]$SkipBackup)
    $scriptPath = Join-Path $RootDir "scripts\ensure_secrets.py"
    $argsList = @($scriptPath)
    if ($SkipBackup) { $argsList += "--skip-backup" }
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        & uv run --no-project python @argsList
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python @argsList
    } else {
        Write-Error "uv or python is required to generate cryptographic secrets."
        exit 1
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "==> 1. Checking .env (development profile)..."
if (-not (Test-Path ".env")) {
    Copy-Item ".env.development.example" ".env"
    Invoke-EnsureSecrets -SkipBackup
    if ($EnsureSecrets) {
        Write-Host "    Created .env and populated generated secrets."
        exit 0
    }
    Write-Host "    Created .env from .env.development.example (fill in OPENAI_API_KEY, OPENAI_CHAT_MODEL, TOKEN_ENCRYPTION_KEY)."
} else {
    if ($EnsureSecrets) {
        Invoke-EnsureSecrets
        exit 0
    }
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

docker compose exec -T db psql -U app -d voicefood -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS vector;"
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

Get-Content -Raw (Join-Path $RootDir "scripts\db_constraints.sql") | docker compose exec -T db psql -U app -d voicefood -v ON_ERROR_STOP=1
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
    npm install
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "Done! Next steps:"
Write-Host "  1. Edit .env and set OPENAI_API_KEY, OPENAI_CHAT_MODEL, and TOKEN_ENCRYPTION_KEY."
Write-Host "  2. Run backend : cd backend && uv run uvicorn app.main:app --reload"
Write-Host "  3. Run agent   : cd agent && uv run python agent.py download-files && uv run python agent.py dev"
Write-Host "  4. Run frontend: cd frontend && npm run dev"
