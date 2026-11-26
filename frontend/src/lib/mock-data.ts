import type { ChatMessage, ConversationSummary } from "@/lib/types";

export const mockUser = { name: "Dev User", email: "dev@example.com" };

export const mockConversations: ConversationSummary[] = [
    {
        id: "c1",
        created_at: "2026-10-28T09:12:00Z",
        updated_at: "2026-10-30T16:40:00Z",
        summary: "The user asked about the blockers and deadlines for Project X.",
    },
    {
        id: "c2",
        created_at: "2026-10-26T10:00:00Z",
        updated_at: "2026-10-26T10:20:00Z",
        summary: "The user asked for a short summary of this week's emails.",
    },
    {
        id: "c3",
        created_at: "2026-10-24T08:00:00Z",
        updated_at: "2026-10-24T08:00:00Z",
        summary: null,
    },
];

export const mockMessages: ChatMessage[] = [
    { id: "m1", role: "user", content: "What are the blockers on Project X?" },
    {
        id: "m2",
        role: "assistant",
        route: "external",
        answer:
            "The Project X launch deadline moved to Friday, March 14. [GMAIL-1] The goals page lists expanding into two new markets. [NOTION-1] The budget was approved at $40,000. The kickoff was on May 2. [GMAIL-1]",
        plan: {
            route: "external",
            reasoning:
                "The question asks about project status, so I searched email for deadline changes and Notion for the project goals.",
            steps: [
                { source: "gmail", keywords: ["Project X", "deadline"], status: null, person: null, time_range: "last_30_days" },
                { source: "notion", keywords: ["Project X", "goals"], status: null, person: null, time_range: "any" },
            ],
        },
        sources: [
            {
                ref: "gmail:1",
                source: "gmail",
                title: "Deadline moved",
                snippet: "The Project X launch deadline moved to Friday, March 14.",
                url: "https://mail.google.com/mail/u/0/#all/example1",
                author: "priya@example.com",
                timestamp: "2026-10-29T11:30:00Z",
                cite_id: "GMAIL-1",
            },
            {
                ref: "notion:1",
                source: "notion",
                title: "Project X Goals",
                snippet: "Goal 1: expand into two new markets. Goal 2: reduce onboarding time.",
                url: "https://www.notion.so/example",
                author: null,
                timestamp: "2026-10-20T09:00:00Z",
                cite_id: "NOTION-1",
            },
        ],
        check: {
            checked: true,
            sentences: [
                { text: "The Project X launch deadline moved to Friday, March 14. [GMAIL-1]", verified: true, issues: [] },
                { text: "The goals page lists expanding into two new markets. [NOTION-1]", verified: true, issues: [] },
                { text: "The budget was approved at $40,000.", verified: false, issues: ["missing_citation"] },
                { text: "The kickoff was on May 2. [GMAIL-1]", verified: false, issues: ["weak_support"] },
            ],
        },
    },
];