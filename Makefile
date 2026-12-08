# Short commands for the local Docker stack (docker-compose.yml). Same commands as dev.ps1.
#
#   make up                      build and start API, worker, Postgres and Redis
#   make down                    stop the stack (data stays in the named volumes)
#   make logs [s=worker]         follow logs
#   make migrate                 apply database migrations and the queue schema
#   make test [args="-k jira"]   run pytest against the traceback_test database
#   make check                   ruff, mypy and pytest
#   make ci                      everything CI runs (.github/workflows/ci.yml)

.PHONY: up down logs migrate test check ci

up:
	docker compose up -d --build --wait api worker
	@echo "API: http://localhost:8000/health  (first time: make migrate)"

down:
	docker compose down

logs:
	docker compose logs -f --tail=200 $(s)

migrate:
	docker compose run --rm --build tools sh -c "alembic upgrade head && python scripts/apply_queue_schema.py"

test:
	docker compose run --rm --build tools pytest $(args)

# EXE002 is off: Docker Desktop shows files mounted from Windows as executable.
check:
	docker compose run --rm --build tools sh -c "ruff check --ignore EXE002 src tests eval && mypy src tests eval && pytest"

# Locally, next build also reads frontend/.env.local; CI uses dummy values instead.
ci:
	docker compose run --rm --build tools sh -c "ruff check --ignore EXE002 src tests eval && mypy src tests eval && (alembic heads | grep -c head | grep -qx 1 || (echo 'Alembic has more than one head'; exit 1)) && pytest"
	docker build --target runtime -t traceback-backend:ci ./backend
	cd frontend && pnpm install --frozen-lockfile && pnpm lint && pnpm exec next typegen && pnpm exec tsc --noEmit && pnpm test && pnpm build
