export type Source = "jira" | "notion" | "gmail";
export type Route = "no_retrieval" | "memory" | "external" | "both";
export type TimeRange = "any" | "last_24_hours" | "last_7_days" | "last_30_days";
export type CitationIssue = "missing_citation" | "invalid_citation" | "weak_support";

export interface PlanStep {
    source: Source;
    keywords: string[];
    status: string | null;
    person: string | null;
    time_range: TimeRange;
}

export interface Plan {
    route: Route;
    reasoning: string;
    steps: PlanStep[];
}

export interface Evidence {
    ref: string;
    source: Source;
    title: string;
    snippet: string;
    url: string;
    author: string | null;
    timestamp: string | null;
    cite_id: string | null;
}

export interface SentenceCheck {
    text: string;
    verified: boolean;
    issues: CitationIssue[];
}

export interface AnswerCheck {
    checked: boolean;
    sentences: SentenceCheck[];
}

export interface ConversationSummary {
    id: string;
    created_at: string;
    updated_at: string;
    summary: string | null;
}

export interface UserMessage {
    id: string;
    role: "user";
    content: string;
}

export interface AssistantMessage {
    id: string;
    role: "assistant";
    answer: string;
    route: Route;
    plan: Plan | null;
    sources: Evidence[];
    check: AnswerCheck;
}

export type ChatMessage = UserMessage | AssistantMessage;