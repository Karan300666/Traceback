from datetime import datetime

from pydantic import BaseModel, Field

from app.db.models import ConnectionStatus, Provider


class StartOut(BaseModel):
    authorization_url: str


class SiteOut(BaseModel):
    id: str
    name: str
    url: str


class ConnectionOut(BaseModel):
    provider: Provider
    status: ConnectionStatus  # needs_site: Jira is connected but a site must be chosen
    account: str | None
    connected_at: datetime
    site: SiteOut | None = None  # Jira: the site that is searched


class CompleteConnectRequest(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=10, max_length=256)


class ChooseSiteRequest(BaseModel):
    site_id: str = Field(min_length=1, max_length=64)
