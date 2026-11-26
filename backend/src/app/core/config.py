from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: SecretStr
    gemini_model: str = "gemini-3.5-flash"
    embedding_model: str = "gemini-embedding-001"
    notion_client_id: str | None = None
    notion_client_secret: SecretStr | None = None
    notion_redirect_uri: str = "http://localhost:3000/connect/notion/callback"
    database_url: SecretStr
    memory_min_similarity: float = 0.60
    memory_duplicate_similarity: float = 0.95
    memory_candidate_similarity: float = 0.5
    evidence_min_similarity: float = 0.80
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



@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]