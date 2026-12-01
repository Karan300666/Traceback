import type { ReactNode } from "react";

import { ISSUE_LABELS } from "@/lib/labels";
import { safeHttpUrl } from "@/lib/safe-url";
import type { Evidence, SentenceCheck } from "@/lib/types";
import { cn } from "@/lib/utils";

// Not the text of a Markdown link ("[KST-131](https://...)"); same as backend/src/app/agent/citations.py.
const CITATION_GROUP = /\[([A-Z]+-\d+(?:\s*,\s*[A-Z]+-\d+)*)\](?!\()/g;

function CitationChip({ id, source, pending }: { id: string; source?: Evidence; pending?: boolean }) {
    const href = source ? safeHttpUrl(source.url) : undefined;
    const base =
        "mx-0.5 inline-flex items-center rounded border px-1 align-baseline text-[0.7rem] leading-5 font-medium";

    if (pending) {
        // The answer is still streaming: sources arrive with the full answer.
        return <span className={cn(base, "text-muted-foreground")}>{id}</span>;
    }
    if (!source || !href) {
        return (
            <span className={cn(base, "border-destructive/50 text-destructive")} title="No matching source">
                {id}
            </span>
        );
    }
    return (
        <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            title={source.title}
            className={cn(base, "text-muted-foreground hover:bg-muted hover:text-foreground")}
        >
            {id}
        </a>
    );
}

export function renderWithCitations(
    text: string,
    sources: Map<string, Evidence>,
    { pending = false }: { pending?: boolean } = {},
): ReactNode[] {
    const parts: ReactNode[] = [];
    let last = 0;
    for (const match of text.matchAll(CITATION_GROUP)) {
        const start = match.index ?? 0;
        if (start > last) parts.push(text.slice(last, start));
        for (const id of match[1].split(",").map((s) => s.trim())) {
            parts.push(<CitationChip key={`${start}-${id}`} id={id} source={sources.get(id)} pending={pending} />);
        }
        last = start + match[0].length;
    }
    if (last < text.length) parts.push(text.slice(last));
    return parts;
}

export function SentenceView({
    sentence,
    sources,
}: {
    sentence: SentenceCheck;
    sources: Map<string, Evidence>;
}) {
    const flagged = !sentence.verified;
    const reason = sentence.issues.map((issue) => ISSUE_LABELS[issue]).join("; ");

    return (
        <>
            <span
                title={flagged ? reason : undefined}
                className={cn(
                    flagged &&
                    "rounded-sm bg-amber-500/10 underline decoration-amber-500 decoration-dotted underline-offset-4",
                )}
            >
                {renderWithCitations(sentence.text, sources)}
                {flagged && <span className="sr-only"> (unverified: {reason})</span>}
            </span>{" "}
        </>
    );
}