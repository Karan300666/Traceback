import { trace } from "@opentelemetry/api";
import { type NextRequest } from "next/server";

/**
 * Receives CSP violation reports from browsers: the legacy `report-uri` format
 * (application/csp-report) and the Reporting API format of `report-to` (application/reports+json).
 *
 * Records only the violated directive, the blocked resource's origin (or a keyword such as
 * "inline" or "eval") and the page's path. Never full URLs, query strings, tokens or cookies.
 * Each report is a console line and, when LOGFIRE_TOKEN is set, a `csp_violation` span.
 *
 * Public and unauthenticated, so bodies are capped and reports rate-limited in memory (per
 * server instance: the frontend has no shared store, which is enough to stop a flood).
 */

const MAX_BODY_BYTES = 16 * 1024;
const MAX_REPORTS_PER_BODY = 10;
const WINDOW_MS = 60_000;
const PER_CLIENT_LIMIT = 30;
const GLOBAL_LIMIT = 300;
const MAX_TRACKED_CLIENTS = 5_000;

const tracer = trace.getTracer("traceback-frontend");

let windowStart = 0;
let globalCount = 0;
const clientCounts = new Map<string, number>();

/** True when this client may send another report in the current minute. */
function allow(client: string, now: number): boolean {
  if (now - windowStart >= WINDOW_MS) {
    windowStart = now;
    globalCount = 0;
    clientCounts.clear();
  }
  const count = clientCounts.get(client) ?? 0;
  if (count >= PER_CLIENT_LIMIT || globalCount >= GLOBAL_LIMIT) return false;
  if (clientCounts.size < MAX_TRACKED_CLIENTS || clientCounts.has(client)) clientCounts.set(client, count + 1);
  globalCount += 1;
  return true;
}

/** The body as text, or null once it is larger than MAX_BODY_BYTES (stops reading there). */
async function readCapped(request: NextRequest): Promise<string | null> {
  const declared = Number(request.headers.get("content-length") ?? "0");
  if (declared > MAX_BODY_BYTES) return null;
  if (!request.body) return "";
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BODY_BYTES) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  return new TextDecoder().decode(Buffer.concat(chunks));
}

interface Violation {
  directive: string;
  blocked: string;
  path: string;
}

const KEYWORDS = new Set(["inline", "eval", "wasm-eval", "self", "trusted-types-policy", "trusted-types-sink"]);

function directiveOf(value: unknown): string {
  const first = typeof value === "string" ? value.trim().split(/\s+/)[0] : "";
  return /^[a-z-]{1,40}$/.test(first) ? first : "unknown";
}

/** Origin of a blocked URL, its scheme for data:/blob:, or a CSP keyword such as "inline". */
function blockedOf(value: unknown): string {
  if (typeof value !== "string" || !value) return "unknown";
  if (KEYWORDS.has(value)) return value;
  try {
    const url = new URL(value);
    if (["http:", "https:", "ws:", "wss:"].includes(url.protocol)) return url.origin;
    return url.protocol.replace(/:$/, "").slice(0, 20);
  } catch {
    return "unknown";
  }
}

function pathOf(value: unknown): string {
  if (typeof value !== "string") return "unknown";
  try {
    return new URL(value).pathname.slice(0, 200);
  } catch {
    return "unknown";
  }
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

/** Both report formats, reduced to directive, blocked origin and path. */
function violationsOf(payload: unknown): Violation[] {
  // report-uri: {"csp-report": {"violated-directive", "effective-directive", "blocked-uri", "document-uri"}}
  const legacy = asRecord(asRecord(payload)?.["csp-report"]);
  if (legacy) {
    return [
      {
        directive: directiveOf(legacy["effective-directive"] ?? legacy["violated-directive"]),
        blocked: blockedOf(legacy["blocked-uri"]),
        path: pathOf(legacy["document-uri"]),
      },
    ];
  }
  // report-to: [{"type": "csp-violation", "body": {"effectiveDirective", "blockedURL", "documentURL"}}]
  if (!Array.isArray(payload)) return [];
  return payload
    .slice(0, MAX_REPORTS_PER_BODY)
    .map(asRecord)
    .filter((report) => report?.type === "csp-violation")
    .map((report) => asRecord(report?.body))
    .filter((body): body is Record<string, unknown> => body !== null)
    .map((body) => ({
      directive: directiveOf(body.effectiveDirective ?? body.violatedDirective),
      blocked: blockedOf(body.blockedURL),
      path: pathOf(body.documentURL),
    }));
}

export async function POST(request: NextRequest) {
  const client = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || "unknown";
  if (!allow(client, Date.now())) return new Response(null, { status: 429 });

  const type = request.headers.get("content-type") ?? "";
  if (!type.includes("application/csp-report") && !type.includes("application/reports+json") && !type.includes("application/json")) {
    return new Response(null, { status: 415 });
  }
  const raw = await readCapped(request);
  if (raw === null) return new Response(null, { status: 413 });

  let payload: unknown;
  try {
    payload = JSON.parse(raw);
  } catch {
    return new Response(null, { status: 400 });
  }

  for (const violation of violationsOf(payload)) {
    console.warn(JSON.stringify({ event: "csp_violation", ...violation }));
    tracer
      .startSpan("csp_violation", {
        attributes: {
          "csp.directive": violation.directive,
          "csp.blocked": violation.blocked,
          "csp.path": violation.path,
        },
      })
      .end();
  }
  return new Response(null, { status: 204 });
}
