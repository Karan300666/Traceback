# Short commands for the local Docker stack (docker-compose.yml). Same commands as dev.ps1.
#
#   make up                      build and start API, worker, Postgres and Redis
#   make down                    stop the stack (data stays in the named volumes)
#   make logs [s=worker]         follow logs
#   make migrate                 apply database migrations and the queue schema
#   make test [args="-k jira"]   run pytest against the traceback_test database
#   make check                   ruff, mypy and pytest

.PHONY: up down logs migrate test check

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
