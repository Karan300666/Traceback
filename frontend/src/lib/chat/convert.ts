import type { ApiMessage, ChatMessage, ConversationSummary } from "@/lib/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const TITLE_MAX_CHARS = 80;

export function isUuid(value: unknown): value is string {
    return typeof value === "string" && UUID.test(value);
}

/** Same rule as the backend's make_title, so a new chat's title matches before a reload. */
export function makeTitle(question: string): string | null {
    const title = question.split(/\s+/).filter(Boolean).join(" ").slice(0, TITLE_MAX_CHARS).trimEnd();
    return title || null;
}

export function conversationLabel(conversation: Pick<ConversationSummary, "title">): string {
    return conversation.title ?? "Untitled conversation";
}

/** Turns a stored message into what MessageView renders, so history looks like a live answer. */
export function toChatMessage(message: ApiMessage): ChatMessage {
    if (message.role === "user") {
        return { id: message.id, role: "user", content: message.content };
    }
    const meta = message.metadata;
    if (meta) {
        return {
            id: message.id,
            role: "assistant",
            answer: message.content,
            route: meta.route,
            plan: meta.plan,
            sources: meta.sources,
            // Saved while the follow-up check ran and never updated (it failed): not verified.
            check: meta.check.pending ? { ...meta.check, pending: false, checked: false } : meta.check,
        };
    }
    // Answers saved before metadata existed: plain text, no trace, sources or citation warning.
    return {
        id: message.id,
        role: "assistant",
        answer: message.content,
        route: "no_retrieval",
        plan: null,
        sources: [],
        check: { checked: false, sentences: [{ text: message.content, verified: true, issues: [] }] },
    };
}

// Not the text of a Markdown link ("[KST-131](https://...)"), like backend/src/app/agent/citations.py.
const CITATION_TAGS = /\s*\[[A-Z]+-\d+(?:\s*,\s*[A-Z]+-\d+)*\](?!\()/g;

/** An answer as clean text for copying: citation tags like [GMAIL-1] removed. */
export function plainAnswerText(answer: string): string {
    return answer
        .replace(CITATION_TAGS, "")
        .replace(/[ \t]+([.,;:!?])/g, "$1")
        .replace(/[ \t]{2,}/g, " ")
        .trim();
}
