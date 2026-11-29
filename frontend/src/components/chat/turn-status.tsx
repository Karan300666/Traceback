"use client";

import { LoaderCircle, RotateCcw, TriangleAlert, WifiOff } from "lucide-react";

import { PipelineStatus } from "@/components/chat/pipeline-status";
import { StreamingAnswer } from "@/components/chat/streaming-answer";
import { Button } from "@/components/ui/button";
import { useCountdown } from "@/hooks/use-countdown";
import type { TurnFailure, TurnView } from "@/lib/chat/chat-session";
import { CHAT_MESSAGES } from "@/lib/messages";

const FAILURE_TEXT: Record<TurnFailure["kind"], string> = {
    run_failed: CHAT_MESSAGES.runFailedDetail,
    rate_limited: CHAT_MESSAGES.rateLimitedInline,
    bad_message: CHAT_MESSAGES.badMessage,
};

/** Progress, failure or lost-connection notice shown under a question until its answer arrives. */
export function TurnStatus({ turn, onRetry }: { turn: TurnView; onRetry: () => void }) {
    switch (turn.phase) {
        case "sending":
        case "planning":
            return <PipelineStatus phase="planning" sources={[]} />;
        case "searching":
            return <PipelineStatus phase="searching" sources={turn.sources} />;
        case "answering":
            return <StreamingAnswer text={turn.draft} />;
        case "failed":
            return turn.failure ? <FailedTurn failure={turn.failure} onRetry={onRetry} /> : null;
        case "lost":
            return <LostTurn replaced={turn.lostReason === "replaced"} />;
    }
}

function FailedTurn({ failure, onRetry }: { failure: TurnFailure; onRetry: () => void }) {
    // Mounted when the failure happens, so the countdown starts from retry_after.
    const { seconds, active } = useCountdown(failure.kind === "rate_limited" ? failure.retryAfter : 0);

    return (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm">
            <TriangleAlert className="size-4 text-destructive" />
            <span className="flex-1">{FAILURE_TEXT[failure.kind]}</span>
            <Button size="sm" variant="outline" onClick={onRetry} disabled={active}>
                {active ? <LoaderCircle className="animate-spin motion-reduce:animate-none" /> : <RotateCcw />}
                {active ? `Retry in ${seconds}s` : "Retry"}
            </Button>
        </div>
    );
}

function LostTurn({ replaced }: { replaced: boolean }) {
    return (
        <div role="status" className="flex flex-wrap items-center gap-3 rounded-xl border px-3 py-2 text-sm text-muted-foreground">
            <WifiOff className="size-4" />
            <span className="flex-1">
                {replaced ? CHAT_MESSAGES.movedToOtherTab : CHAT_MESSAGES.connectionLostDetail}
            </span>
            {!replaced && (
                <Button size="sm" variant="outline" onClick={() => window.location.reload()}>
                    Reload
                </Button>
            )}
        </div>
    );
}
