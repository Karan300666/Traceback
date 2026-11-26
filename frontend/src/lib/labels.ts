import type { CitationIssue, Route, Source, TimeRange } from "@/lib/types";

export const ROUTE_LABELS: Record<Route, string> = {
    no_retrieval: "Answered directly",
    memory: "From your memories",
    external: "Searched your sources",
    both: "Sources and memories",
};

export const SOURCE_LABELS: Record<Source, string> = {
    jira: "Jira",
    notion: "Notion",
    gmail: "Gmail",
};

export const TIME_RANGE_LABELS: Record<TimeRange, string> = {
    any: "Any time",
    last_24_hours: "Last 24 hours",
    last_7_days: "Last 7 days",
    last_30_days: "Last 30 days",
};

export const ISSUE_LABELS: Record<CitationIssue, string> = {
    missing_citation: "No citation for this claim",
    invalid_citation: "This citation does not match any source",
    weak_support: "The cited source does not clearly support this",
};