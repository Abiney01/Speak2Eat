$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
$Script = Join-Path $PSScriptRoot "check_env.py"

if (Get-Command python -ErrorAction SilentlyContinue) {
    & python $Script @args
    exit $LASTEXITCODE
} elseif (Get-Command uv -ErrorAction SilentlyContinue) {
    & uv run --directory (Join-Path $RootDir "backend") python $Script @args
    exit $LASTEXITCODE
} else {
    Write-Error "Python or uv is required to run check-env."
    exit 1
}
