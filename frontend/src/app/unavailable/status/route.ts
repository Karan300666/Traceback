import { connection } from "next/server";

/**
 * Health check for the /unavailable page: asks FastAPI's /ready on the server and answers only
 * { ok: true | false }, so the browser never calls the backend directly and learns nothing else.
 *
 * Results are shared for a moment per server instance, so many open tabs polling at once cost
 * the backend one /ready call.
 */

const TIMEOUT_MS = 3_000;
const REUSE_MS = 2_000;

let last: { ok: boolean; at: number } | null = null;
let inFlight: Promise<boolean> | null = null;

async function backendReady(): Promise<boolean> {
  const baseUrl = process.env.API_URL?.replace(/\/$/, "");
  if (!baseUrl) return false;
  try {
    const response = await fetch(`${baseUrl}/ready`, {
      cache: "no-store",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return response.ok;
  } catch {
    return false;
  }
}

async function check(): Promise<boolean> {
  if (last && Date.now() - last.at < REUSE_MS) return last.ok;
  inFlight ??= backendReady()
    .then((ok) => {
      last = { ok, at: Date.now() };
      return ok;
    })
    .finally(() => {
      inFlight = null;
    });
  return inFlight;
}

export async function GET() {
  await connection(); // always at request time, never prerendered
  const ok = await check();
  return Response.json({ ok }, { headers: { "Cache-Control": "no-store" } });
}
