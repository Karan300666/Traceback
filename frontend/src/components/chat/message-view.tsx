import { TriangleAlert } from "lucide-react";

import { SentenceView } from "@/components/chat/sentence-view";
import { SourcesList } from "@/components/chat/sources-list";
import { TraceBlock } from "@/components/chat/trace-block";
import type { ChatMessage } from "@/lib/types";

export function MessageView({ message }: { message: ChatMessage }) {
    if (message.role === "user") {
        return (
            <div className="ml-auto max-w-[85%] rounded-2xl bg-primary px-4 py-2 whitespace-pre-wrap text-primary-foreground">
                {message.content}
            </div>
        );
    }

    const sourcesById = new Map(
        message.sources.flatMap((s) => (s.cite_id ? [[s.cite_id, s] as const] : [])),
    );
    const unchecked = message.route !== "no_retrieval" && !message.check.checked;

    return (
        <div className="space-y-3">
            {message.plan && <TraceBlock plan={message.plan} />}
            <p className="leading-7">
                {message.check.sentences.map((sentence, index) => (
                    <SentenceView key={index} sentence={sentence} sources={sourcesById} />
                ))}
            </p>
            {unchecked && (
                <p className="flex items-center gap-2 text-xs text-muted-foreground">
                    <TriangleAlert className="size-3.5" />
                    Citations could not be verified for this answer.
                </p>
            )}
            <SourcesList sources={message.sources} />
        </div>
    );
}