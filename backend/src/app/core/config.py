from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # OpenAI. FAST: planner, citation judge, memory extraction, summaries. ANSWER: the answer.
    # Pinned dated snapshots, so behaviour does not change under us.
    openai_api_key: SecretStr
    openai_model_fast: str = "gpt-5.4-mini-2026-03-17"
    openai_model_answer: str = "gpt-5.4-2026-03-05"
    # The planner on its own setting, so it can move to a faster model without the other
    # FAST-tier calls (it uses openai_reasoning_effort_fast).
    openai_model_planner: str = "gpt-5.4-mini-2026-03-17"
    # Both models accept none (default), low, medium, high, xhigh.
    openai_reasoning_effort_fast: str = "none"
    openai_reasoning_effort_answer: str = "low"
    # Per request; the SDK retries once on 429, 5xx, timeouts and connection errors.
    llm_timeout_seconds: float = 45.0
    llm_max_retries: int = 1
    # Upper bound for one whole question, so a stuck run never blocks the user's queue.
    turn_timeout_seconds: float = 150.0
    notion_client_id: str | None = None
    notion_client_secret: SecretStr | None = None
    notion_redirect_uri: str = "http://localhost:3000/connect/notion/callback"
    # Atlassian OAuth 2.0 (3LO) app for Jira Cloud (developer.atlassian.com/console/myapps).
    jira_client_id: str | None = None
    jira_client_secret: SecretStr | None = None
    jira_redirect_uri: str = "http://localhost:3000/connect/jira/callback"
    database_url: SecretStr
    # Similarity thresholds depend on the embedding model; re-tune them with
    # scripts/similarity_check.py after changing it. Tuned for text-embedding-3-small
    # (2026-11-28): related question->memory 0.17-0.38 vs unrelated <=0.07; fact paraphrases
    # 0.93-0.94 vs different facts on one topic 0.66-0.74; same-topic facts 0.66-0.74 vs
    # other topics 0.24.
    memory_min_similarity: float = 0.15
    memory_duplicate_similarity: float = 0.90
    memory_candidate_similarity: float = 0.45
    # Evidence is kept when it scores at least evidence_min_similarity and within
    # evidence_relative_margin of the best match. Real emails score lower than short samples
    # (long, mixed bodies): 0.26-0.38 for relevant mail vs <=0.15 for unrelated, so the floor
    # only drops clear junk and the relative margin does the real filtering.
    evidence_min_similarity: float = 0.25
    evidence_relative_margin: float = 0.15
    # Semantic router (agent/router.py): skip the planner only when the question's best route
    # scores at least router_min_similarity and leads the next route by router_min_margin.
    # Tune with scripts/router_check.py. Set 2026-11-30 on 48 held-out questions: general
    # questions score low against any examples (0.20-0.43), so the margin does the work; every
    # wrong route there had a margin under 0.04, and 0.08 accepted 30 with none wrong.
    # Follow-up citation check (agent/citations.py): a cited sentence at or above HIGH (with its
    # numbers/dates in the evidence) is supported, below LOW its citation is weak, in between
    # the LLM judge decides. An uncited fact at or above MEMORY_SUPPORT against a recalled
    # memory needs no citation. Checked 2026-11-30 (scripts/citation_support_check.py, and 31
    # cited sentences of real answers against the judge): all 10 sentences at or above 0.65
    # were confirmed by the judge; supported sentences scored as low as 0.26, overlapping
    # unrelated ones (0.17-0.30), so LOW is 0: nothing is marked weak without the judge.
    citation_support_high: float = 0.65
    citation_support_low: float = 0.0
    citation_memory_support: float = 0.80
    # Search results are reused for this long, per user and identical search (0 turns it off).
    search_cache_ttl_seconds: int = 60
    router_min_similarity: float = 0.25
    router_min_margin: float = 0.08
    # A search plan also searches every connected source the planner left out, with its
    # keywords (agent/nodes/planner.py). The searches run at the same time, so this costs
    # little time; the planner often skipped the one source that held part of the answer.
    planner_search_all_sources: bool = True
    auth_secret: SecretStr
    internal_api_key: SecretStr
    resend_api_key: SecretStr | None = None
    email_from: str = "onboarding@resend.dev"
    frontend_origin: str = "http://localhost:3000"
    verification_ttl_minutes: int = 60
    verification_code_max_attempts: int = 20
    redis_url: SecretStr
    google_client_id: str
    google_client_secret: SecretStr
    google_redirect_uri: str
    encryption_keys: SecretStr
    ws_ticket_ttl_seconds: int = 300
    ws_idle_timeout_seconds: int = 300
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    refresh_grace_seconds: int = 5
    session_max_days: int = 90
    queue_database_url: SecretStr
    password_reset_ttl_minutes: int = 30
    google_signin_client_id: str | None = None
    google_signin_client_secret: SecretStr | None = None
    google_signin_redirect_uri: str = "http://localhost:3000/auth/google/callback"
    sign_in_code_ttl_minutes: int = 10
    sign_in_code_max_attempts: int = 5
    # Pydantic Logfire. Without a token, tracing still runs locally but nothing is sent.
    logfire_token: SecretStr | None = None
    environment: str = "development"
    # Evaluation only (backend/eval): Gmail, Notion and Jira searches read the fake workspace in
    # this directory instead of the real APIs (app/tools/fixtures.py). Refused in production.
    eval_fixtures_dir: Path | None = None

    @model_validator(mode="after")
    def _no_fixtures_in_production(self) -> "Settings":
        if self.eval_fixtures_dir is not None and is_production(self.environment):
            raise ValueError("EVAL_FIXTURES_DIR must not be set when ENVIRONMENT is production")
        return self


def is_production(environment: str) -> bool:
    return environment.strip().lower() in {"production", "prod"}


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]