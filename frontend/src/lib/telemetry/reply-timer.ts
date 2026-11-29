import { trace } from "@opentelemetry/api";

/**
 * "chat_reply_client": time from pressing send until the answer event arrives in the browser.
 *
 * Exported by the Logfire browser SDK (set up in src/instrumentation-client.ts), which registers
 * the global tracer used here. The span is created when the answer arrives, with its start time
 * set to the moment of sending (Logfire's own span helpers cannot backdate a start), so only
 * answered questions produce one. Records turn_id and conversation_id only, never text.
 * Without browser tracing configured, the tracer is a no-op.
 */

export const REPLY_SPAN_NAME = "chat_reply_client";

/** Epoch milliseconds with sub-millisecond precision, on the same clock as span end times. */
export function nowMs(): number {
    return performance.timeOrigin + performance.now();
}

export function recordReplyTime(sentAtMs: number, turnId: string, conversationId: string): void {
    const span = trace.getTracer("traceback-browser").startSpan(REPLY_SPAN_NAME, {
        startTime: sentAtMs,
        attributes: { turn_id: turnId, conversation_id: conversationId },
    });
    span.end(nowMs());
}
