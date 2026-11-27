# Traceback

Workplace assistant: answers questions from the user's Gmail and Notion (Jira planned) with
verified citations and long-term memory.

- `backend/`: FastAPI, SQLAlchemy (async), Alembic, LangGraph agent, Procrastinate jobs, Postgres + pgvector, Redis. Python 3.11, managed with `uv`.
- `frontend/`: Next.js 16 (App Router), React 19, Tailwind 4, shadcn/Base UI. Managed with `pnpm`. Read `frontend/AGENTS.md` before writing Next.js code: this version differs from older docs.

## Commands

| Where | Command | Purpose |
|---|---|---|
| backend | `uv run uvicorn app.main:app --reload --port 8000 --timeout-graceful-shutdown 5` | API and WebSocket (the shutdown limit stops open browser sockets from stalling reloads) |
| backend | `uv run python -m app.worker` | Background jobs (emails, memory, summaries) |
| backend | `uv run alembic upgrade head` | Apply migrations |
| backend | `uv run pytest` / `uv run ruff check src tests` / `uv run mypy src tests` | Checks (tests use the database in `DATABASE_URL`) |
| frontend | `pnpm dev` / `pnpm lint` / `pnpm build` | Dev server and checks |

## Frontend environment (`frontend/.env.local`)

| Variable | Secret | Purpose |
|---|---|---|
| `API_URL` | no | Backend base URL, used only on the server (e.g. `http://localhost:8000`). |
| `INTERNAL_API_KEY` | **yes** | Sent as `X-Internal-Key` on internal auth calls. Server only. |
| `AUTH_SECRET` | **yes** | Verifies access-token JWTs in the proxy and server components. Server only. |
| `GOOGLE_SIGNIN_CLIENT_ID`, `GOOGLE_SIGNIN_REDIRECT_URI` | no | Google sign-in. |
| `NEXT_PUBLIC_WS_URL` | no | Chat WebSocket URL the browser connects to, e.g. `ws://localhost:8000/ws/chat` (`wss://` in production). |
| `LOGFIRE_TOKEN` | **yes** | Pydantic Logfire write token. Optional: without it the Next.js server sends no traces. Server only (`src/instrumentation.ts`). |

`NEXT_PUBLIC_*` values are inlined into the browser bundle at build time: never put a secret in one, and rebuild after changing it.

## Observability (Pydantic Logfire)

Backend settings in `backend/.env` (all optional):

| Variable | Default | Purpose |
|---|---|---|
| `LOGFIRE_TOKEN` | unset | Write token. Unset: nothing is sent. The API and worker can share one token. |
| `ENVIRONMENT` | `development` | Shown on every trace, to filter dev from production. |
| `LOGFIRE_CAPTURE_LLM_CONTENT` | `false` | `true` records Gemini prompts and replies. They contain users' emails and pages: local debugging only. |
| `GEMINI_FALLBACK_MODELS`, `LLM_TIMEOUT_SECONDS`, `TURN_TIMEOUT_SECONDS` | see `config.py` | Model fallback order and time limits. |

Setup lives in `backend/src/app/core/observability.py` and `frontend/src/instrumentation.ts`. Rules:

- Never put question, answer, prompt, email or page text in a span or log. Record ids, counts, routes, model names and error codes.
- FastAPI request arguments are not recorded (only validation error locations); SQL is recorded without parameter values; Redis without values; HTTP without bodies; Next.js URLs without query strings.
- A tracing integration that fails to start is skipped with a warning; tracing must never stop the app.
- Tests force `LOGFIRE_TOKEN=""`, so test runs never send traces.

The backend accepts a WebSocket only when the page's origin equals its `FRONTEND_ORIGIN` exactly (`http://localhost:3000` by default), so open the app at that origin, not `127.0.0.1`.

## Chat rules

- The access token never reaches the browser. The browser gets a one-time WebSocket ticket from the `getWsTicket()` server action and connects with `?ticket=`.
- Every server action that touches user data calls `getSession()`.
- Socket protocol and reconnect rules live in `frontend/src/lib/chat/chat-socket.ts`; keep them in sync with `backend/src/app/api/routes/ws.py` and `backend/src/app/realtime/`.
- Never log message content in the backend.
