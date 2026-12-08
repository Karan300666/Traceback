# Traceback

Workplace assistant: answers questions from the user's Gmail, Notion and Jira with verified
citations and long-term memory.

- `backend/`: FastAPI, SQLAlchemy (async), Alembic, LangGraph agent, Procrastinate jobs, Postgres + pgvector, Redis. Python 3.12, managed with `uv`; containerized with Docker (below).
- `frontend/`: Next.js 16 (App Router), React 19, Tailwind 4, shadcn/Base UI. Managed with `pnpm`. Read `frontend/AGENTS.md` before writing Next.js code: this version differs from older docs.

## Commands

| Where | Command | Purpose |
|---|---|---|
| backend | `uv run uvicorn app.main:app --reload --port 8000 --timeout-graceful-shutdown 5 --no-server-header` | API and WebSocket (the shutdown limit stops open browser sockets from stalling reloads) |
| backend | `uv run python -m app.worker` | Background jobs (emails, memory, summaries) |
| backend | `uv run alembic upgrade head` | Apply migrations |
| backend | `uv run pytest` / `uv run ruff check src tests eval` / `uv run mypy src tests eval` | Checks (tests use the local Postgres and Redis containers, see "Tests") |
| backend | `uv run python -m eval.run` | Evaluation on the fake workspace, graded by an OpenAI model (README, "Evaluation"; costs money). Not part of Docker: it keeps its own setup and is run manually by the user; never change or run it unasked |
| repo root | `.\dev.ps1 up\|down\|logs [service]\|migrate\|test [args]\|check\|ci` (or `make ...`, same commands) | Local Docker stack (below); `ci` runs everything CI runs |
| frontend | `pnpm dev` / `pnpm lint` / `pnpm build` / `pnpm test` | Dev server and checks (`pnpm test`: Node's built-in test runner on `src/**/*.test.ts`, no test library) |

Never open, read or print `.env` files (`backend/.env`, `backend/.env.docker`, `frontend/.env.local`): they hold real secrets. Take variable names from `backend/.env.example`, `backend/.env.docker.example` and `backend/src/app/core/config.py`.

## Docker (local stack)

- `backend/Dockerfile` builds one image for the API and the worker; the command chooses which runs (default `uvicorn app.main:app --host 0.0.0.0 --port 8000`; worker `python -m app.worker`). Targets: `runtime` (default, production: venv with the app installed, `alembic/`, `scripts/apply_queue_schema.py`, non-root user `app`, `HEALTHCHECK` on `/health`) and `dev` (adds the dev group, editable install, used by compose). No `.env` file goes into the image (`backend/.dockerignore`); settings come from the environment. The image runs Python 3.12, like `backend/.python-version`.
- `docker-compose.yml` (repo root, development only): `postgres` (`pgvector/pgvector:pg17`, volume `pgdata`, host port **5433**), `redis` (`redis:7-alpine`, host port **6380**), `api` (`--reload`, port 8000), `worker` (restarted by `watchfiles` on code changes), and `tools` (profile `tools`, for one-off commands). Services wait for Postgres and Redis to be healthy, and restart `unless-stopped` (after a crash, e.g. `watchfiles` failing on the Windows mount, or a Docker Desktop restart). Only `src`, `tests`, `scripts`, `alembic`, `eval` and `pyproject.toml` are mounted, never `backend/` as a whole, so `backend/.env` (Neon, Upstash) never reaches a container. `WATCHFILES_FORCE_POLLING` is on because Docker Desktop on Windows does not pass file events into containers.
- Settings come from `backend/.env.docker` (copy of `backend/.env.docker.example`); compose always overrides `DATABASE_URL` (`postgresql+psycopg://…@postgres:5432/traceback`), `QUEUE_DATABASE_URL` (plain `postgresql://…`, as Procrastinate needs) and `REDIS_URL` (`redis://redis:6379/0`). Leave unused optional values commented out: an empty value loads as `""`, not as unset.
- Migrations are a release step, never run on container start: `.\dev.ps1 migrate` runs `alembic upgrade head && python scripts/apply_queue_schema.py`. In production run the same command once per deploy with the `runtime` image, against Neon. Production keeps Neon and Upstash.
- The frontend is not containerized (Vercel); run `pnpm dev` with `API_URL=http://localhost:8000`.
- `check` in a container: ruff runs with `--ignore EXE002` (Docker Desktop shows files mounted from Windows as executable), and the mypy and ruff caches live in the `toolcache` volume (a cold mypy run takes minutes).

## Tests

`tests/conftest.py` points the app at `traceback_test` in the local Postgres container and at Redis database 1 of the local Redis container, whatever `DATABASE_URL` and `REDIS_URL` say (defaults `localhost:5433` and `localhost:6380`; the `tools` service sets `TEST_DATABASE_URL` / `TEST_REDIS_URL` to the compose hosts). It refuses a non-local host or a database name not ending in `_test`. Every run drops and recreates the database and runs `alembic upgrade head` (the queue schema is not needed). Required settings get dummy values, so tests need no secrets. Tests never touch Neon or Upstash: keep it that way. `.\dev.ps1 test` runs them in a container; `uv run pytest` on the host works too while the stack is up.

## CI (GitHub Actions)

`.github/workflows/ci.yml` runs on every push and pull request to `main`. CI must be green before merging to `main`; run `.\dev.ps1 ci` (or `make ci`) before pushing. Three jobs, in parallel:

- **Backend**: Python 3.12, `uv sync --frozen`, `ruff check src tests eval`, `mypy src tests eval` (cache kept between runs), a check that Alembic has exactly one head, `alembic upgrade head` plus `scripts/apply_queue_schema.py` on a fresh database, then `pytest -ra`. Postgres (`pgvector/pgvector:pg17`) and Redis (`redis:7-alpine`) are service containers on their standard ports; `TEST_DATABASE_URL` / `TEST_REDIS_URL` point at them.
- **Frontend**: Node 24, pnpm from `packageManager`, `pnpm install --frozen-lockfile`, `pnpm lint`, `next typegen` + `tsc --noEmit`, `pnpm test`, `pnpm build`.
- **Backend image**: builds the `runtime` target of `backend/Dockerfile` (not pushed; GitHub Actions build cache).

Rules:
- CI needs no repository secrets. Backend `AUTH_SECRET`, `INTERNAL_API_KEY` and `ENCRYPTION_KEYS` are generated per run (masked); every other credential is an obviously fake value in the workflow. Never add a real key to the workflow or to GitHub secrets for CI.
- Tests must never reach OpenAI, Google, Notion, Jira, Resend or Logfire: fake them with `monkeypatch` (as `tests/test_llm_openai.py`, `test_email.py`, `test_account_deletion.py` do) or an `httpx.MockTransport`.
- The frontend build gets dummy env values; `API_URL` points at a closed local port, so a page that fetched from the backend at build time would fail the build. Every page must stay rendered on request (see "Security headers").
- A new required setting in `config.py` needs a dummy value in the workflow's backend `env` (and in `tests/conftest.py`). A new frontend env var read at build time needs one in the frontend job.
- The eval benchmark (`backend/eval/run.py`) never runs in CI.

## Frontend environment (`frontend/.env.local`)

| Variable | Secret | Purpose |
|---|---|---|
| `API_URL` | no | Backend base URL, used only on the server (e.g. `http://localhost:8000`). |
| `INTERNAL_API_KEY` | **yes** | Sent as `X-Internal-Key` on internal auth calls. Server only. |
| `AUTH_SECRET` | **yes** | Verifies access-token JWTs in the proxy and server components. Server only. |
| `GOOGLE_SIGNIN_CLIENT_ID`, `GOOGLE_SIGNIN_REDIRECT_URI` | no | Google sign-in. |
| `NEXT_PUBLIC_WS_URL` | no | Chat WebSocket URL the browser connects to, e.g. `ws://localhost:8000/ws/chat` (`wss://` in production). |
| `LOGFIRE_TOKEN` | **yes** | Pydantic Logfire write token. Optional: without it the Next.js server sends no traces. Server only (`src/instrumentation.ts`, and the `/telemetry/v1/traces` route that forwards browser traces). |
| `NEXT_PUBLIC_LOGFIRE_BROWSER` | no | `on` enables browser tracing (`src/instrumentation-client.ts`): only the `chat_reply_client` span. Off when unset. |

| `CSP_REPORT_ONLY` | no | `true` (default) sends the CSP as `Content-Security-Policy-Report-Only`; `false` enforces it. Read per request by the proxy. |
| `OPERATOR_NAME`, `OPERATOR_ADDRESS`, `PRIVACY_CONTACT_EMAIL`, `HOSTING_PROVIDERS`, `DATA_REGION`, `BACKUP_RETENTION`, `LOG_RETENTION` | no | Facts shown on `/privacy` and `/terms` that the code cannot know (`src/lib/legal.ts`). Unset shows a visible `[NAME not set]` marker. Read at build time: rebuild after changing. |

`NEXT_PUBLIC_*` values are inlined into the browser bundle at build time: never put a secret in one, and rebuild after changing it.

## Privacy Policy and Terms (`/privacy`, `/terms`)

- Public, indexable pages (rendered on request, like every page) in `frontend/src/app/(marketing)/{privacy,terms}/page.tsx`, rendered by `components/legal/legal-page.tsx` (table of contents, section anchors, version and date). Their URLs are registered with Google, Notion and Atlassian: never move or rename them, and keep them out of the proxy's session paths (`SESSION_PREFIXES` / `SESSION_EXACT`).
- Linked from the site footer, the auth pages' footer, the signup form ("By creating an account you agree to ..."; no checkbox, nothing stored), the Connections page (data note) and the Settings layout.
- Every statement about data must match the code. When a change affects what is stored, read, sent to a provider, logged, kept or deleted (models, tools, `llm.py`, jobs, `maintenance.py`, observability, cookies, account deletion), update `/privacy` and bump `PRIVACY_VERSION` / `PRIVACY_UPDATED` in `src/lib/legal.ts` (same for the terms). A new use of Google, Notion or Atlassian data needs the users' consent first.
- The Google section quotes the Limited Use statement and requirements verbatim from the Google Workspace API User Data and Developer Policy, and the AI section quotes OpenAI's API data documentation: re-check both pages before changing that wording. Never invent operator facts: add a `LEGAL_FACTS` entry instead.

## Security headers

- **Frontend CSP** (`frontend/src/proxy.ts`, string built by `src/lib/security/csp.ts`, tested in `csp.test.ts`): a fresh nonce per request (16 random bytes, base64), set as `x-nonce` and as the CSP on the request (Next.js reads the nonce from it and adds it to its own scripts) and as the CSP on the response, plus `Reporting-Endpoints`. The proxy runs on every path except `_next/static`, `_next/image`, `favicon.ico` and files with an extension; the session check and silent refresh run only for `SESSION_PREFIXES` / `SESSION_EXACT` (the proxy's paths before the CSP), every other page just gets the CSP.
- Nonces need every page rendered on request: the root layout reads `headers()` (and passes the nonce to `next-themes`, whose inline theme script needs it), and `cacheComponents` / `partialPrefetching` stay off (their prebuilt shells cannot carry a nonce). Pass the nonce to any future `<Script>` or inline `<script>`.
- **Any new external origin the browser loads or calls (script, API, WebSocket, image, font, frame) must be added to `csp.ts`**, or it is blocked once the CSP is enforced. Today the only one is the WebSocket origin from `NEXT_PUBLIC_WS_URL`; the browser never calls `API_URL`, and browser traces go through our own `/telemetry/v1/traces`. `style-src` keeps `'unsafe-inline'` (React SSR, Motion and GSAP write style attributes).
- `CSP_REPORT_ONLY` (default `true`) chooses `Content-Security-Policy-Report-Only`. Reports go to `frontend/src/app/csp-report/route.ts` (`report-uri` and `report-to`): it logs only the directive, the blocked origin (or `inline` / `eval`) and the page path, as a `csp_violation` console line and a `csp_violation` span (Logfire, when `LOGFIRE_TOKEN` is set). Bodies over 16 KB are refused; 30 reports a minute per client and 300 in all, in memory per server instance.
- **Other frontend headers** (`frontend/next.config.ts` `headers()`, also on static files): `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, and HSTS (`max-age=63072000; includeSubDomains`, no `preload`) in production. `Referrer-Policy: no-referrer` on pages whose URL carries a secret (`NO_REFERRER_PATHS`: `/verify-email`, `/reset-password`, the Google and connect OAuth callbacks): add any new page with a token in its URL there. `poweredByHeader: false`.
- **Backend** (`backend/src/app/core/security_headers.py`, plain ASGI middleware, HTTP only): `nosniff`, `X-Frame-Options: DENY`, `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`, `Referrer-Policy: no-referrer`, HSTS when `ENVIRONMENT` is production, and `Cache-Control: no-store` on `/auth/*` and on every request with an `Authorization` header. `/docs`, `/redoc` and `/openapi.json` exist only outside production and get no CSP (Swagger UI needs its CDN and inline script). Unhandled 500s come from Starlette's outermost error handler and carry none of these headers. uvicorn runs with `--no-server-header` (Dockerfile, compose). Tests: `tests/test_security_headers.py`.

## AI provider (OpenAI)

All model calls go through `backend/src/app/services/llm.py` (Responses API: `responses.create`, and `responses.parse` with a Pydantic `text_format`) and `embeddings.py` (`text-embedding-3-small`, 1536 dimensions to match the pgvector columns). Settings in `backend/.env`:

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | **required, secret** | The app does not start without it. |
| `OPENAI_MODEL_FAST` | `gpt-5.4-mini-2026-03-17` | Citation judge, memory extraction and conflicts, summaries, small-talk answers. |
| `OPENAI_MODEL_PLANNER` | `gpt-5.4-mini-2026-03-17` | The planner (chosen by its schema, `RetrievalPlan`), at `OPENAI_REASONING_EFFORT_FAST`. |
| `OPENAI_MODEL_ANSWER` | `gpt-5.4-2026-03-05` | The answer (`tier="answer"`, passed only by `generate_answer`). |
| `OPENAI_REASONING_EFFORT_FAST` / `_ANSWER` | `none` / `low` | Both models accept none, low, medium, high, xhigh. |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`, `TURN_TIMEOUT_SECONDS` | `45`, `1`, `150` | Per request, SDK retries, whole question. |
| `MEMORY_MIN_SIMILARITY`, `MEMORY_CANDIDATE_SIMILARITY`, `MEMORY_DUPLICATE_SIMILARITY`, `EVIDENCE_MIN_SIMILARITY`, `EVIDENCE_RELATIVE_MARGIN` | see `config.py` | Embedding thresholds: re-tune with `scripts/similarity_check.py` when the embedding model changes. |
| `CITATION_SUPPORT_HIGH`, `CITATION_SUPPORT_LOW`, `CITATION_MEMORY_SUPPORT` | `0.65`, `0` (off), `0.80` | Follow-up citation check (below). Re-check with `scripts/citation_support_check.py` and against the judge on real answers. |

Routing (`agent/router.py`, node `route_question` after `load_context`; it always makes the plan):

1. Rule: a message made only of greetings, thanks, acknowledgements or goodbyes is small talk (no model call), answered by `OPENAI_MODEL_FAST` at effort `none` (`tier="small_talk"`).
2. Semantic router: the question is embedded once (the vector stays in the state as `question_vector`) and compared with the versioned examples in `agent/router_examples.toml`. A route is used only when its score is at least `ROUTER_MIN_SIMILARITY` (0.25) and leads the next route by `ROUTER_MIN_MARGIN` (0.08). `general` and `needs_memory` skip the planner; `needs_search` never does (only the planner writes search keywords); `general` right after a retrieval answer (`previous_route`) also goes to the planner.
3. The planner starts at the same time as the router's embedding call and is cancelled when the router decides, so an undecided question waits only for the planner. `plan_source` (and `route_decided_by` on `chat_turn`) records rule, semantic or planner.
4. Once the question's vector exists, the user's memories are recalled with it while the planner runs (`memory_search` span with `prefetched`). They are used when the plan needs memory, and also by a search-only (`external`) plan when some were recalled (the planner cannot see them; this costs no request); if they found nothing and the planner wrote a different `memory_query`, `memory_search` recalls again with that query.
5. The planner's plan is repaired rather than rejected for small mistakes (`validate_plan`: a memory route without `memory_query` recalls with the question; `both` without a usable step becomes `memory`). The fallback plan searches the question's distinctive words, not the whole question. With `PLANNER_SEARCH_ALL_SOURCES` (default on), a search plan also searches every connected source the planner left out, with its keywords and no status or time filter (`cover_sources`).

After changing the examples, bump their `version` and re-check the thresholds with `scripts/router_check.py` (held-out questions; `--bench` adds counts for `bench/questions.toml`). Never copy benchmark questions into the examples.

Citation check (`agent/citations.py`), in two stages:

Sentences are split by `split_sentences`: a citation tag written after the full stop (`... $12,000. [GMAIL-1] He ...`, or glued to it) belongs to the sentence before it, and Markdown link text (`[KST-131](url)`) is never a citation (the same pattern is in `frontend/src/components/chat/sentence-view.tsx` and `lib/chat/convert.ts`).

1. `quick_check`, in code, sent with the `answer` event: citation ids not in the evidence (`invalid_citation`), and specific facts (numbers, dates, amounts, addresses, months, weekdays) with no citation (`missing_citation`; only when evidence exists and no memories were recalled, since memories are never cited). `check.pending` is true when the follow-up has work.
2. `final_check`, after the answer is sent (its own trace `citation_check_followup`, linked to `chat_turn`): a cited sentence scoring at least `CITATION_SUPPORT_HIGH` against its cited evidence, with every number and date of the sentence found in that evidence, is supported; an uncited fact scoring at least `CITATION_MEMORY_SUPPORT` against a recalled memory is fine; everything else goes to the LLM judge, which sees only those sentences. The result replaces `metadata.check` of the saved message (`update_message_check`) and is sent as `check_update`. The WebSocket session is free for the next question once the answer is sent. Over HTTP, `/chat` runs both stages before responding.

Rules: never send `temperature` (reasoning models may reject it); keep static instructions in `system` and only variable content in `prompt` (prompt caching); refusals, empty or incomplete output raise `LLMOutputError` (a `ValueError`, which callers already retry or fall back on); every structured-output schema must be valid for strict mode (all fields required, optional ones nullable, no defaults).

Scripts (from `backend/`): `scripts/latency_bench.py --email <user>` (reply latency for the questions in the git-ignored `bench/questions.toml`, see `scripts/bench_questions.example.toml`: runs as an existing user with their stored connections, skips follow-up jobs, deletes only the conversations it tagged; results in `bench/`; tokens and cost come from the OpenAI spans, so they include the follow-up citation check; `--offset`/`--per-type` run a slice, `--compare BEFORE AFTER` prints p50/p95 for two labels; the script also runs on older checkouts, for before/after runs from a git worktree), `scripts/similarity_check.py` (threshold tuning), `scripts/compare_answer_models.py` (10 sample questions through the answer step with both models: answers, tokens, cost), `scripts/reset_ai_data.py --yes` (one-off dev cleanup: deletes all memories and conversations; refuses in production).

## Evaluation (`backend/eval/`)

- `uv run python -m eval.run` runs the 125 questions of `eval/questions.yaml` through `run_turn` against the fake Kestrel workspace in `eval/fixtures/`. It grades them with an OpenAI model (`eval/grader.py`: `gpt-5.4-2026-03-05` at effort `high` by default, overridable with `EVAL_GRADER_MODEL` / `EVAL_GRADER_EFFORT`; PyYAML is in the `eval` dependency group, which `dev` includes) and writes `eval/results/<run_id>/` plus `eval/results/latest.md`. Results are fake data and safe to commit. A question fails only on its answer (a missing key fact, an unsupported claim, a wrong citation, a wrong refusal, a followed injection); routing is reported in its own column. Key facts ask only for what the question asks, and the rubric (`eval/grader_prompt.md`) judges meaning, not wording.
- Fixtures mode (`EVAL_FIXTURES_DIR`, set only by `eval/run.py`): `fetch_source` calls `app/tools/fixtures.py`, which runs the real tool code against fake Gmail, Notion and Jira APIs (an `httpx.MockTransport`), never touching tokens, connections or the search cache. The planner's date is the fixtures' frozen "now". `Settings` refuses fixtures mode when `ENVIRONMENT` is production, and every fixture load checks again: keep both guards.
- The run uses a throwaway `eval-<hex>@example.invalid` user (placeholder connections, fake memories), deleted at the end; `--cleanup` removes leftovers. Follow-up jobs are skipped.
- When tool code changes how it calls an API (new endpoint, parameter or query syntax), update the fake API in `fixtures.py` too; `tests/test_eval_fixtures.py` covers it. Keep `tests/test_eval_dataset.py` passing when editing questions or fixtures, and never copy eval questions into `router_examples.toml`.

## Sources (Gmail, Notion, Jira)

OAuth flows live in `backend/src/app/services/connections.py` (one state per flow, bound to the user and provider, usable once; tokens encrypted at rest; refresh under a Redis lock; on a 401, `refresh_after_unauthorized` reuses a token another request just got). Search tools: `backend/src/app/tools/{gmail,notion,jira}.py`; all log counts only, never search terms.

- Gmail uses the REST API with `httpx` (no Google client library): the queries of a search group run concurrently, at most 8 emails are read, 4 at a time. Notion matches titles only: when the keywords find fewer than 3 pages, their single words are searched too; pages rank by how many searches found them (a search finding few pages counts more), and at most 3 are read, all at once. When pages tie at that cut-off, or no title matches (then an empty query lists the newest 50 pages), the tied pages are ordered by how close their titles are to the question (the router's vector, passed in the `fetch_source` payload; one embedding call for the titles) and up to 5 are read. Ranking embeds all candidates in one request (`embed_many`) and reuses the router's question vector; each item scores the better of its similarity to the question and to its own source's search keywords (a follow-up like "tickets for them?" names its topic only in the keywords). An item containing every word of a search of its source (two words or more) is kept even below the relative threshold.
- Search cache (`services/search_cache.py`, Redis, `SEARCH_CACHE_TTL_SECONDS`, default 60, 0 turns it off): the same search (source, keywords, status, person, time range) by the same user reuses its results. The key holds the user id and an HMAC of the search (no query text); the value is encrypted with `ENCRYPTION_KEYS`. Connecting, disconnecting or choosing a Jira site purges that source for the user. Any cache error counts as a miss. `latency_bench.py` purges it before every question; `--ask-twice` measures a repeat.

Jira (Atlassian OAuth 2.0 3LO) settings in `backend/.env`: `JIRA_CLIENT_ID`, `JIRA_CLIENT_SECRET`, `JIRA_REDIRECT_URI` (default `http://localhost:3000/connect/jira/callback`). Create the app at developer.atlassian.com/console/myapps with the Jira API scopes `read:jira-work` and `read:jira-user` and that callback URL.

- Atlassian uses rotating refresh tokens: every refresh returns a new refresh token, which must replace the stored one (a bad one gets 403 `invalid_grant` and the connection becomes `needs_reconnect`).
- After connecting, the account's Jira sites come from accessible-resources (only those with `read:jira-work`). One site is used directly; several put the connection in `needs_site` until the user picks one on the Connections page (`GET /connections/jira/sites`, `PUT /connections/jira/site`).
- The model never writes JQL: `tools/jira.py` builds it from the planner's fields, keeps only safe characters in search words, quotes and escapes every value, and always adds a restriction (the `/rest/api/3/search/jql` endpoint requires a bounded query).
- Text search never matches issue keys: keywords that are keys are read with `GET /rest/api/3/issue/{key}` (a 404 skips it; JQL `key =` would fail the whole query for an unknown key). Ranking always keeps an issue the plan asked for by key, and keeps each searched source's best item when it is within twice `EVIDENCE_RELATIVE_MARGIN` of the best.
- Atlassian documents no token revocation endpoint for 3LO apps: disconnecting deletes our tokens, and the UI points the user to id.atlassian.com/manage-profile/apps.

## Observability (Pydantic Logfire)

Backend settings in `backend/.env` (all optional):

| Variable | Default | Purpose |
|---|---|---|
| `LOGFIRE_TOKEN` | unset | Write token. Unset: nothing is sent. The API and worker can share one token. |
| `ENVIRONMENT` | `development` | Shown on every trace, to filter dev from production. |

Setup lives in `backend/src/app/core/observability.py` and `frontend/src/instrumentation.ts`. Rules:

- Never put question, answer, prompt, email or page text in a span or log. Record ids, counts, routes, model names and error codes.
- OpenAI calls are traced by manual spans in `llm.py` / `embeddings.py` (call type, model, effort, tokens incl. cached and reasoning, estimated cost, latency, errors) plus the `openai.tokens` metric per call type. Do not use `logfire.instrument_openai()`: it always records prompts and responses and cannot be told not to.
- FastAPI request arguments are not recorded (only validation error locations); SQL is recorded without parameter values; Redis without values; HTTP without bodies; Next.js URLs without query strings.
- A tracing integration that fails to start is skipped with a warning; tracing must never stop the app.
- Reply latency (`backend/src/app/core/turn_trace.py`): one `chat_turn` span per question, from receiving it until the answer is sent (attributes: ids, route, `route_decided_by` (`planner`, `rule` or `semantic`), planned sources, evidence count, token totals, `estimated_cost_usd`, `time_to_plan_ms`, `time_to_first_token_ms` (first `answer_delta`), `time_to_answer_ms`, `outcome`). WebSocket turns are their own trace, linked to the connection span. Agent steps are child spans named after the node (`agent/tracing.py`). Background jobs always start a new trace (`jobs/tasks.py`). Work that is not part of the reply (the `done` event, job enqueue) goes after the span ends.
- Browser: `chat_reply_client` (send pressed until the answer event arrives), exported through `/telemetry/v1/traces`, which requires a session, adds the token server-side and passes only that span with `turn_id` and `conversation_id`.
- Tests force `LOGFIRE_TOKEN=""`, so test runs never send traces.

The backend accepts a WebSocket only when the page's origin equals its `FRONTEND_ORIGIN` exactly (`http://localhost:3000` by default), so open the app at that origin, not `127.0.0.1`.

## Account deletion

- `DELETE /auth/account` (`services/account_deletion.py`): a password account sends `current_password`; an account without one sends a 6-digit `code` from `POST /auth/account/deletion-code` (table `account_deletion_codes`, HMAC purpose `account-deletion`, same TTL and attempts as sign-in codes). Failed attempts are limited per user (`ACCOUNT_DELETE_FAIL`, fail-closed).
- Order: verify, revoke connections at their providers (never blocks), end all sessions and denylist their access tokens, send the "account was deleted" email directly (3 quick tries, never blocks; a queued job could not find the user), then one `DELETE FROM users` whose cascade removes everything else. A new table with a `user_id` must use `ON DELETE CASCADE`.
- Every job that takes a user, conversation or message id must return quietly when it no longer exists (`tests/test_account_deletion.py` checks this).

## Chat rules

- Database round trips dominate reply time when the database is remote (about 300 ms each to Neon from a dev machine). Opening a connection costs seconds (TCP, TLS, authentication), so pooled connections are kept: no pre-ping and no timed recycling; a connection idle for `IDLE_PING_SECONDS` (30) is pinged at checkout and replaced if dead. pgvector's type ids are looked up once per process, not on every new connection. Use `SingleStatementSession` (autocommit, one round trip) for a single read or a single atomic write; use `SessionLocal` when several statements must succeed together. A turn's setup is one statement (`conversations.start_turn`: ownership check, question insert, summary, recent messages, connected sources), and so is saving a message (`add_message`).

- The access token never reaches the browser. The browser gets a one-time WebSocket ticket from the `getWsTicket()` server action and connects with `?ticket=`.
- Every server action that touches user data calls `getSession()`.
- Socket protocol and reconnect rules live in `frontend/src/lib/chat/chat-socket.ts`; keep them in sync with `backend/src/app/api/routes/ws.py` and `backend/src/app/realtime/`.
- Events of one turn, in order: `started` → `plan` → `answer_delta`* → `answer` → `check_update`? → `done`. `error` (with a `code`) can replace the rest at any point. Only ever add event types; never rename or remove one.
  - `answer_delta` `{turn_id, text}`: a piece of the answer while the model writes it. The first is sent at once, later ones combined at most every 40 ms (`DELTA_INTERVAL`); together they are the answer text. If `error` follows, the client drops the partial text.
  - `answer`: the full answer with route, sources and citation check. It is what is saved and what history shows, unchanged by streaming.
  - `check_update` `{turn_id, message_id, check}`: the final citation marks, sent only when `answer.check.pending` was true. After `answer` the next question may already be sent, so events of two turns can interleave; each carries its `turn_id`. A message saved with `pending` that never got its update is shown as not verified.
- Never log message content in the backend.
