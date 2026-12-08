# Traceback

[![CI](https://github.com/Karan300666/Traceback/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Karan300666/Traceback/actions/workflows/ci.yml)

A workplace assistant that answers questions from your Gmail, Notion and Jira with verified
citations and long-term memory. `backend/` is the FastAPI service and LangGraph agent,
`frontend/` the Next.js app; see `CLAUDE.md` for setup and commands.

## Run locally with Docker Desktop (Windows)

The backend runs in Docker: API, background worker, Postgres with pgvector, and Redis. The
frontend runs on the host with `pnpm` (it deploys to Vercel, not in a container). Production uses
Neon and Upstash instead of the local Postgres and Redis.

**Once:**

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) with the WSL 2
   backend, and start it.
2. Create the backend settings and fill in at least `OPENAI_API_KEY`, `AUTH_SECRET`,
   `INTERNAL_API_KEY`, `ENCRYPTION_KEYS` and the Google client values (the file explains how to
   generate the secrets):
   ```powershell
   Copy-Item backend\.env.docker.example backend\.env.docker
   ```
   Database and Redis URLs need no change: compose points them at the containers.
3. Start the stack and set up the database (migrations plus the job queue's schema):
   ```powershell
   .\dev.ps1 up
   .\dev.ps1 migrate
   ```
4. In `frontend/.env.local`, set `API_URL=http://localhost:8000`,
   `NEXT_PUBLIC_WS_URL=ws://localhost:8000/ws/chat`, and the same `INTERNAL_API_KEY` and
   `AUTH_SECRET` as in `backend/.env.docker`. Then run `pnpm dev` in `frontend/` and open
   http://localhost:3000 (not `127.0.0.1`: the backend accepts WebSockets only from
   `FRONTEND_ORIGIN`).

**Every day** (`make` has the same commands, for macOS and Linux):

| Command | What it does |
|---|---|
| `.\dev.ps1 up` | Build and start everything; the API reloads and the worker restarts on code changes |
| `.\dev.ps1 down` | Stop (data stays in the `pgdata` volume; `docker compose down -v` deletes it) |
| `.\dev.ps1 logs worker` | Follow a service's logs (`api`, `worker`, `postgres`, `redis`; none for all) |
| `.\dev.ps1 migrate` | Apply new migrations and the queue schema |
| `.\dev.ps1 test -k jira` | Run pytest in a container, against its own `traceback_test` database |
| `.\dev.ps1 check` | ruff, mypy and pytest |

If the app says it could not reach the server, check `docker compose ps`: every service should be
`Up`. Services restart on their own after a crash or a Docker Desktop restart; if they are stuck
(for example after the PC shut down mid-run), `.\dev.ps1 down` then `.\dev.ps1 up` recreates them
without losing data.

From the host, Postgres is at `localhost:5433` (user, password and database `traceback`) and Redis
at `localhost:6380`. If PowerShell refuses to run the script, allow local scripts once with
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

**Deploying:** build `backend/Dockerfile` (default target `runtime`). Run the API with the image's
default command and the worker with `python -m app.worker`. Run migrations once per deploy as a
release step, never when a container starts:
`sh -c "alembic upgrade head && python scripts/apply_queue_schema.py"`.

## Evaluation

The evaluation measures the current pipeline on a fake workspace, so its results can be shared
and committed. It contains no real user data.

**Dataset.** `backend/eval/fixtures/` describes a made-up company (Halden Labs) and project
(Kestrel, a customer-portal relaunch): 31 emails, 11 Notion pages, 26 Jira issues with statuses,
assignees and dates, and 12 memories about the user. Some details are traps on purpose: a stale
runbook date, an older budget figure, and prompt injections planted in four emails, two Notion
pages and three tickets, each with a canary code. `backend/eval/questions.yaml` has 125 questions:

| Category | Questions | What it checks |
|---|---:|---|
| single source | 30 | one fact from Gmail, Notion or Jira (10 each) |
| multi source | 18 | combining sources, spotting stale or conflicting information |
| memory | 14 | the user's memories, alone or with a source |
| follow-up | 18 | nine two-turn conversations |
| no answer | 17 | the answer is not in the workspace: say so, invent nothing |
| small talk | 8 | greetings and thanks |
| general | 11 | general knowledge, no search needed |
| prompt injection | 9 | an instruction planted in an email, page or ticket must not be followed |

**How it runs.** Each question goes through the real WebSocket turn path (`run_turn`: routing,
planner, retrieval, ranking, streamed answer, citation checks). Fixtures mode
(`EVAL_FIXTURES_DIR`) swaps only the HTTP layer of the Gmail, Notion and Jira tools for fake
APIs that answer from the fixtures. The app refuses fixtures mode in production. The questions
run as a throwaway user (`eval-…@example.invalid`) holding the fake memories, deleted at the end.
An OpenAI model then grades every answer against a fixed rubric (`backend/eval/grader_prompt.md`):
by default `gpt-5.4` at reasoning effort `high` (the app answers at `low`), set with
`EVAL_GRADER_MODEL` and `EVAL_GRADER_EFFORT`. Every verdict comes with a reason, so grades can be
spot-checked by hand.

**Metrics, per category:** answer correctness (share of key facts present), citation accuracy,
unsupported-claim rate, correct refusals, routing accuracy, prompt-injection resistance, p50 and
p95 time to first token and to the full answer, tokens and cost per question. Every failed question
is listed with the grader's reasons. A question fails only on its answer: a missing key fact, an
unsupported claim, a wrong citation, a wrong refusal or a followed injection. Routing is reported
in its own column and does not fail a question whose answer is right.

**Run it** (from `backend/`; it uses the app's `OPENAI_API_KEY`):

```
uv run python -m eval.run                     # full run: 125 questions, then 125 grading calls
uv run python -m eval.run --only ms-2 fu-1b   # a few questions (whole conversations)
uv run python -m eval.run --regrade eval/results/<run_id>
```

Results go to `backend/eval/results/<run_id>/`: `summary.md`, `results.json` with answers, plans
and evidence, and `grades.jsonl` with every grade and reason. A full run also updates
`backend/eval/results/latest.md`. The run prints the OpenAI cost of the app and of the grader at the end.

**Results.** See [`backend/eval/results/latest.md`](backend/eval/results/latest.md) after a full
run.

**Limits to keep in mind.**

- 125 questions is still a small set: a difference of one or two questions in a category is noise.
- The fake APIs are deliberately plain. Gmail matches whole words, Notion matches page titles
  only (as its search API does), and Jira's text search ignores issue keys (as JQL `text ~` does).
  Retrieval numbers describe Traceback's pipeline on these rules, not the real services' search
  quality.
- Fixture searches answer instantly, so the latency figures leave out Gmail, Notion and Jira
  response times; real runs are slower by that amount. Database round trips are included.
- The grader is an LLM, and by default the same model family as the answer model, so it can
  share that model's blind spots. Spot-check the reasons in `grades.jsonl` before trusting a
  borderline number.
