import { NextResponse, type NextRequest } from "next/server";

import { safeNextPath } from "@/lib/safe-redirect";
import { newOAuthFlow, OAUTH_COOKIE, oauthCookieOptions, serializeFlow } from "@/lib/server/oauth";

export function GET(request: NextRequest) {
  const clientId = process.env.GOOGLE_SIGNIN_CLIENT_ID;
  const redirectUri = process.env.GOOGLE_SIGNIN_REDIRECT_URI;
  if (!clientId || !redirectUri) {
    return NextResponse.redirect(new URL("/login?error=google_unavailable", request.url));
  }

  const { flow, challenge } = newOAuthFlow(safeNextPath(request.nextUrl.searchParams.get("next")));
  const url = new URL("https://accounts.google.com/o/oauth2/v2/auth");
  url.search = new URLSearchParams({
    client_id: clientId,
    redirect_uri: redirectUri,
    response_type: "code",
    scope: "openid email profile",
    state: flow.state,
    nonce: flow.nonce,
    code_challenge: challenge,
    code_challenge_method: "S256",
    prompt: "select_account",
  }).toString();

  const response = NextResponse.redirect(url);
  response.headers.set("Cache-Control", "no-store");
  response.cookies.set(OAUTH_COOKIE, serializeFlow(flow), oauthCookieOptions());
  return response;
}