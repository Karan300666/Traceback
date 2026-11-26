from enum import StrEnum

from pydantic import BaseModel


class Route(StrEnum):
    NO_RETRIEVAL = "no_retrieval"
    MEMORY = "memory"
    EXTERNAL = "external"
    BOTH = "both"


class Source(StrEnum):
    JIRA = "jira"
    NOTION = "notion"
    GMAIL = "gmail"


class TimeRange(StrEnum):
    ANY = "any"
    LAST_24_HOURS = "last_24_hours"
    LAST_7_DAYS = "last_7_days"
    LAST_30_DAYS = "last_30_days"


class SearchStep(BaseModel):
    source: Source
    keywords: list[str]
    status: str | None
    person: str | None
    time_range: TimeRange


class RetrievalPlan(BaseModel):
    reasoning: str
    route: Route
    memory_query: str | None
    steps: list[SearchStep]