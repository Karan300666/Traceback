import { renderWithCitations } from "@/components/chat/sentence-view";
import type { Evidence } from "@/lib/types";

/** A citation tag the model has started but not finished, e.g. "[GMAIL-" at the end. */
const PARTIAL_TAG = /\[[A-Z0-9,\s-]*$/;
const NO_SOURCES = new Map<string, Evidence>();

/** The answer while it streams in. The full answer (with sources and checks) replaces it. */
export function StreamingAnswer({ text }: { text: string }) {
    const visible = text.replace(PARTIAL_TAG, "");
    return (
        <p className="leading-7" aria-busy="true">
            {renderWithCitations(visible, NO_SOURCES, { pending: true })}
            <span
                aria-hidden="true"
                className="ml-0.5 inline-block h-4 w-1.5 animate-pulse bg-foreground/50 align-middle motion-reduce:animate-none"
            />
        </p>
    );
}
