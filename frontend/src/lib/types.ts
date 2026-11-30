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
    /** The follow-up check is still running; a check_update event brings the final marks. */
    pending?: boolean;
}

export interface ConversationSummary {
    id: string;
    title: string | null;
    summary: string | null;
    created_at: string;
    updated_at: string;
}

export interface ConversationPage {
    items: ConversationSummary[];
    next_cursor: string | null;
}

/** What the backend stores on an assistant message (`messages.metadata`). */
export interface TurnMetadata {
    route: Route;
    plan: Plan;
    sources: Evidence[];
    check: AnswerCheck;
}

/** One message from GET /conversations/{id}/messages. */
export interface ApiMessage {
    id: string;
    role: "user" | "assistant";
    content: string;
    created_at: string;
    metadata: TurnMetadata | null;
}

export interface MessagePage {
    items: ApiMessage[];
    next_cursor: string | null;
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

// ---------- WebSocket protocol (backend app/api/routes/ws.py, app/realtime/turn.py) ----------

export type ChatErrorCode =
    | "busy" // another question is still being answered: one at a time
    | "rate_limited"
    | "conversation_not_found"
    | "run_failed"
    | "bad_message"
    | "unknown_message_type";

export type ServerEvent =
    | { type: "started"; turn_id: string; conversation_id: string }
    | ({ type: "plan"; turn_id: string } & Plan)
    /** A piece of the answer while the model writes it; the full answer event follows. */
    | { type: "answer_delta"; turn_id: string; text: string }
    | {
          type: "answer";
          turn_id: string;
          conversation_id: string;
          message_id: string;
          answer: string;
          route: Route;
          sources: Evidence[];
          check: AnswerCheck;
      }
    /** The final citation marks for an answer already shown (after the follow-up check). */
    | { type: "check_update"; turn_id: string; message_id: string; check: AnswerCheck }
    | { type: "done"; turn_id: string }
    | { type: "error"; code: ChatErrorCode; turn_id?: string; retry_after?: number }
    | { type: "pong" };

/** Events delivered to the view that asked a question. `connection_lost` is generated locally. */
export type TurnEvent =
    | Exclude<ServerEvent, { type: "pong" }>
    | { type: "connection_lost"; reason: "dropped" | "replaced" };
