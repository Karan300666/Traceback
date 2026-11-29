import { type NextRequest } from "next/server";

import { logfireBaseUrl } from "@/lib/logfire-endpoint";
import { verifyAccessToken } from "@/lib/server/jwt";
import { ACCESS_COOKIE } from "@/lib/server/session";
import { REPLY_SPAN_NAME } from "@/lib/telemetry/reply-timer";

/**
 * Browser traces (OTLP JSON from the Logfire browser SDK) forwarded to Logfire with the
 * server-only LOGFIRE_TOKEN, so no token is ever in the browser.
 *
 * - Signed-in users only (the access-token cookie), and small bodies only.
 * - Only "chat_reply_client" spans pass, with only turn_id and conversation_id (plus Logfire's
 *   own logfire.* fields): nothing else the browser might add reaches Logfire.
 */

const MAX_BODY_BYTES = 256 * 1024;
const ALLOWED_ATTRIBUTES = new Set(["turn_id", "conversation_id"]);

interface OtlpAttribute {
    key?: unknown;
}
interface OtlpSpan {
    name?: unknown;
    attributes?: OtlpAttribute[];
}
interface OtlpScopeSpans {
    spans?: OtlpSpan[];
}
interface OtlpResourceSpans {
    scopeSpans?: OtlpScopeSpans[];
}
interface OtlpTraces {
    resourceSpans?: OtlpResourceSpans[];
}

const allowedAttribute = (a: OtlpAttribute) =>
    typeof a.key === "string" && (ALLOWED_ATTRIBUTES.has(a.key) || a.key.startsWith("logfire."));

/** Keep only chat_reply_client spans and their allowed attributes. Returns null if none are left. */
function onlyReplySpans(body: OtlpTraces): OtlpTraces | null {
    const resourceSpans = (body.resourceSpans ?? [])
        .map((resource) => ({
            ...resource,
            scopeSpans: (resource.scopeSpans ?? [])
                .map((scope) => ({
                    ...scope,
                    spans: (scope.spans ?? [])
                        .filter((span) => span.name === REPLY_SPAN_NAME)
                        .map((span) => ({ ...span, attributes: (span.attributes ?? []).filter(allowedAttribute) })),
                }))
                .filter((scope) => scope.spans.length > 0),
        }))
        .filter((resource) => resource.scopeSpans.length > 0);
    return resourceSpans.length > 0 ? { resourceSpans } : null;
}

export async function POST(request: NextRequest) {
    const token = process.env.LOGFIRE_TOKEN;
    if (!token) return new Response(null, { status: 204 }); // tracing off: accept and drop

    const access = request.cookies.get(ACCESS_COOKIE)?.value;
    if (!access || !(await verifyAccessToken(access))) return new Response(null, { status: 401 });

    if (!request.headers.get("content-type")?.includes("application/json")) {
        return new Response(null, { status: 415 });
    }
    const raw = await request.text();
    if (raw.length > MAX_BODY_BYTES) return new Response(null, { status: 413 });

    let filtered: OtlpTraces | null;
    try {
        filtered = onlyReplySpans(JSON.parse(raw) as OtlpTraces);
    } catch {
        return new Response(null, { status: 400 });
    }
    if (!filtered) return new Response(null, { status: 204 });

    try {
        const upstream = await fetch(`${logfireBaseUrl(token)}/v1/traces`, {
            method: "POST",
            headers: { "Content-Type": "application/json", Authorization: token },
            body: JSON.stringify(filtered),
            cache: "no-store",
        });
        return new Response(null, { status: upstream.ok ? 204 : 502 });
    } catch {
        return new Response(null, { status: 502 });
    }
}
