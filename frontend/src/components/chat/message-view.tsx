import { LoaderCircle, TriangleAlert } from "lucide-react";

import { CopyButton } from "@/components/chat/copy-button";
import { SentenceView } from "@/components/chat/sentence-view";
import { SourcesList } from "@/components/chat/sources-list";
import { TraceBlock } from "@/components/chat/trace-block";
import { plainAnswerText } from "@/lib/chat/convert";
import type { ChatMessage } from "@/lib/types";

export function MessageView({ message }: { message: ChatMessage }) {
    if (message.role === "user") {
        return (
            <div className="group/message ml-auto flex max-w-[85%] flex-col items-end gap-1">
                <div className="rounded-2xl bg-primary px-4 py-2 whitespace-pre-wrap text-primary-foreground">
                    {message.content}
                </div>
                {/* Shown on hover or keyboard focus; always on touch screens (no hover). */}
                <CopyButton
                    text={message.content}
                    label="Copy message"
                    className="opacity-0 transition-opacity group-focus-within/message:opacity-100 group-hover/message:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-100"
                />
            </div>
        );
    }

    const sourcesById = new Map(
        message.sources.flatMap((s) => (s.cite_id ? [[s.cite_id, s] as const] : [])),
    );
    const checking = Boolean(message.check.pending);
    const unchecked = message.route !== "no_retrieval" && !message.check.checked && !checking;

    return (
        <div className="space-y-3">
            {message.plan && <TraceBlock plan={message.plan} />}
            <p className="leading-7">
                {message.check.sentences.map((sentence, index) => (
                    <SentenceView key={index} sentence={sentence} sources={sourcesById} />
                ))}
            </p>
            {checking && (
                <p role="status" className="flex items-center gap-2 text-xs text-muted-foreground">
                    <LoaderCircle className="size-3.5 animate-spin motion-reduce:animate-none" />
                    Checking citations against the sources…
                </p>
            )}
            {unchecked && (
                <p className="flex items-center gap-2 text-xs text-muted-foreground">
                    <TriangleAlert className="size-3.5" />
                    Citations could not be verified for this answer.
                </p>
            )}
            <SourcesList sources={message.sources} />
            <div className="-ml-1.5 flex items-center gap-1">
                <CopyButton text={plainAnswerText(message.answer)} label="Copy answer" />
            </div>
        </div>
    );
}
