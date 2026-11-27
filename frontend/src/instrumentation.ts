import type { ReadableSpan, SpanProcessor } from "@opentelemetry/sdk-trace-base";
import { OTLPHttpProtoTraceExporter, registerOTel } from "@vercel/otel";

/**
 * Sends the Next.js server's traces (page renders, server actions, the proxy, fetches to the
 * backend) to Pydantic Logfire. Off unless LOGFIRE_TOKEN is set. Server only: the token
 * never reaches the browser.
 */

const LOGFIRE_REGIONS: Record<string, string> = {
    us: "https://logfire-us.pydantic.dev",
    eu: "https://logfire-eu.pydantic.dev",
};

/**
 * Password-reset, email-verification and OAuth callback URLs carry secrets in the query
 * string (?token=, ?code=, ?state=). Strip every query string before a span is exported.
 */
class StripQueryStrings implements SpanProcessor {
    onStart(): void {}

    onEnd(span: ReadableSpan): void {
        const attributes = span.attributes as Record<string, unknown>;
        for (const [key, value] of Object.entries(attributes)) {
            if (typeof value === "string" && value.includes("?") && /url|target|path|route/i.test(key)) {
                attributes[key] = value.split("?")[0];
            }
        }
    }

    forceFlush(): Promise<void> {
        return Promise.resolve();
    }

    shutdown(): Promise<void> {
        return Promise.resolve();
    }
}

export function register() {
    const token = process.env.LOGFIRE_TOKEN;
    if (!token) return; // tracing off until a token is configured

    const region = /^pylf_v\d+_([a-z]+)_/.exec(token)?.[1] ?? "us";
    const base = LOGFIRE_REGIONS[region] ?? LOGFIRE_REGIONS.us;
    const apiUrl = process.env.API_URL?.replace(/\/$/, "");

    registerOTel({
        serviceName: "traceback-frontend",
        attributes: { "deployment.environment.name": process.env.NODE_ENV ?? "development" },
        traceExporter: new OTLPHttpProtoTraceExporter({
            url: `${base}/v1/traces`,
            headers: { Authorization: token },
        }),
        // Scrub first, then the default export processor.
        spanProcessors: [new StripQueryStrings(), "auto"],
        instrumentationConfig: {
            fetch: {
                // Continue the trace into our own backend only, never to third parties.
                propagateContextUrls: apiUrl ? [apiUrl] : [],
                ignoreUrls: [/logfire-(us|eu)\.pydantic\.dev/],
            },
        },
    });
}
