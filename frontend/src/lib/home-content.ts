import type { Source } from "@/lib/types";

export const STORY_STEPS = [
  { number: "01", title: "You ask", body: "Ask in plain words, the way you would ask a teammate." },
  { number: "02", title: "It plans", body: "An agent decides which sources can answer, and what to search for in each." },
  { number: "03", title: "It searches", body: "Your sources are searched live, and only the relevant results are kept." },
  { number: "04", title: "It proves", body: "Every claim links to its source, and anything unsupported is marked." },
] as const;

export const STORY_QUESTION = "What are the blockers on Project X?";

export const STORY_PLAN_REASONING =
  "Blockers show up in email threads and planning pages, so search Gmail for recent problems and Notion for the plan.";

export const STORY_PLAN: { source: Source; keywords: string; range: string }[] = [
  { source: "gmail", keywords: "Project X, blocker", range: "Last 7 days" },
  { source: "notion", keywords: "Project X", range: "Any time" },
];

export const STORY_RESULTS: { id: string; source: Source; title: string; meta: string }[] = [
  { id: "GMAIL-1", source: "gmail", title: "Payment API rate limit hit again", meta: "Oct 30 · Priya" },
  { id: "GMAIL-2", source: "gmail", title: "Vendor contract delayed", meta: "Oct 29 · Arjun" },
  { id: "NOTION-1", source: "notion", title: "Project X launch plan", meta: "Edited Oct 20" },
];

export const STORY_ANSWER: { text: string; cite: string | null; flagged?: boolean }[] = [
  { text: "The payment API rate limit is blocking checkout testing.", cite: "GMAIL-1" },
  { text: "The vendor contract is delayed until next week.", cite: "GMAIL-2" },
  { text: "Launch is still planned for March 14.", cite: null, flagged: true },
];


export const SOURCE_PANELS: {
  source: Source;
  number: string;
  name: string;
  body: string;
  items: { title: string; meta: string }[];
}[] = [
  {
    source: "gmail",
    number: "01",
    name: "Gmail",
    body: "Threads, announcements, and the deadline change someone mentioned once.",
    items: [
      { title: "Deadline moved to March 14", meta: "Priya · Oct 29" },
      { title: "Vendor contract delayed", meta: "Arjun · Oct 27" },
      { title: "Kickoff notes", meta: "Sam · Oct 12" },
    ],
  },
  {
    source: "notion",
    number: "02",
    name: "Notion",
    body: "Goals, plans, and meeting notes, found by title and read in full.",
    items: [
      { title: "Project X goals", meta: "Edited Oct 20" },
      { title: "Launch plan", meta: "Edited Oct 18" },
      { title: "Weekly sync notes", meta: "Edited Oct 30" },
    ],
  },
  {
    source: "jira",
    number: "03",
    name: "Jira",
    body: "Tickets, status, owners, and what is blocked right now.",
    items: [
      { title: "PX-142 Payment API rate limit", meta: "Blocked" },
      { title: "PX-118 Checkout redesign", meta: "In review" },
      { title: "PX-131 Onboarding emails", meta: "Done" },
    ],
  },
];

export type FeatureVisualKind = "citations" | "sources" | "memory" | "security";

export const FEATURES: { number: string; title: string; body: string; visual: FeatureVisualKind }[] = [
  {
    number: "01",
    title: "Answers with receipts",
    body: "Every claim carries a citation you can click. Sentences without support are flagged, never hidden.",
    visual: "citations",
  },
  {
    number: "02",
    title: "Live, not stale",
    body: "Your sources are searched when you ask, so you see this morning's update, not last month's copy.",
    visual: "sources",
  },
  {
    number: "03",
    title: "Remembers what matters",
    body: "Your role, projects, and preferences are kept as short facts, and you can delete them at any time.",
    visual: "memory",
  },
  {
    number: "04",
    title: "Private by design",
    body: "Read-only access and encrypted tokens. Your apps are searched when you ask, never copied in bulk.",
    visual: "security",
  },
];