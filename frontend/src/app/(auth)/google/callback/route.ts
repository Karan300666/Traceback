import { NextResponse, type NextRequest } from "next/server";

import { safeNextPath } from "@/lib/safe-redirect";
import { internalPost } from "@/lib/server/api";
import { OAUTH_COOKIE, oauthCookieOptions, readFlow, safeEqual } from "@/lib/server/oauth";
import { applyTokenCookies, type TokenResponse } from "@/lib/server/session";

const BACKEND_REASONS: Record<string, string> = {
  email_unverified: "google_email_unverified",
  conflict: "google_conflict",
};

function fail(request: NextRequest, reason: string) {
  const response = NextResponse.redirect(new URL(`/login?error=${reason}`, request.url));
  response.cookies.set(OAUTH_COOKIE, "", oauthCookieOptions(0));
  return response;
}

export async function GET(request: NextRequest) {
  const params = request.nextUrl.searchParams;
  if (params.get("error")) {
    return fail(request, params.get("error") === "access_denied" ? "google_cancelled" : "google_failed");
  }

  // The flow cookie ties this callback to the browser that started the sign-in.
  const flow = readFlow(request.cookies.get(OAUTH_COOKIE)?.value);
  const code = params.get("code");
  const state = params.get("state");
  if (!flow || !code || !state || !safeEqual(state, flow.state)) return fail(request, "google_failed");

  const result = await internalPost<TokenResponse>("/auth/google", {
    code,
    code_verifier: flow.verifier,
    nonce: flow.nonce,
  });
  if (!result.ok) {
    if (result.status === 429) return fail(request, "rate_limited");
    if (result.status === 503) return fail(request, "google_unavailable");
    return fail(request, (result.detail && BACKEND_REASONS[result.detail]) || "google_failed");
  }

  const response = NextResponse.redirect(new URL(safeNextPath(flow.next) ?? "/chat", request.url));
  applyTokenCookies(response, result.data);
  response.cookies.set(OAUTH_COOKIE, "", oauthCookieOptions(0));
  return response;
}