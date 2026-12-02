<#
Short commands for the local Docker stack (docker-compose.yml). Same commands as the Makefile.

  .\dev.ps1 up                 build and start API, worker, Postgres and Redis
  .\dev.ps1 down               stop the stack (data stays in the named volumes)
  .\dev.ps1 logs [service]     follow logs (api, worker, postgres, redis)
  .\dev.ps1 migrate            apply database migrations and the queue schema
  .\dev.ps1 test [pytest args] run pytest against the traceback_test database
  .\dev.ps1 check              ruff, mypy and pytest
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet("up", "down", "logs", "migrate", "test", "check")]
    [string]$Command = "up",
    [Parameter(Position = 1, ValueFromRemainingArguments = $true)]
    [string[]]$Rest = @()
)

# Not "Stop": docker writes progress to stderr, which Windows PowerShell would turn into a
# terminating error when output is redirected. Failures are caught by the exit code below.
Set-Location -LiteralPath $PSScriptRoot

function Invoke-Compose {
    & docker compose @args
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

switch ($Command) {
    "up" {
        Invoke-Compose up -d --build --wait api worker
        Write-Host "API: http://localhost:8000/health  (first time: .\dev.ps1 migrate)"
    }
    "down" { Invoke-Compose down }
    "logs" { Invoke-Compose logs -f --tail=200 @Rest }
    "migrate" {
        Invoke-Compose run --rm --build tools sh -c "alembic upgrade head && python scripts/apply_queue_schema.py"
    }
    "test" { Invoke-Compose run --rm --build tools pytest @Rest }
    "check" {
        # EXE002 is off: Docker Desktop shows files mounted from Windows as executable.
        Invoke-Compose run --rm --build tools sh -c "ruff check --ignore EXE002 src tests eval && mypy src tests eval && pytest"
    }
}
