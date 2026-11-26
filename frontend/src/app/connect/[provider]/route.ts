import { NextResponse, type NextRequest } from "next/server";

import { isConnectableProvider } from "@/lib/connections";
import { authedPost } from "@/lib/server/api";
import { CONNECT_COOKIE, oauthCookieOptions, serializeConnectFlow } from "@/lib/server/oauth";
import { getSession } from "@/lib/server/session";

export async function GET(request: NextRequest, { params }: { params: Promise<{ provider: string }> }) {
  const { provider } = await params;
  const back = (query: string) => NextResponse.redirect(new URL(`/settings/connections?${query}`, request.url));
  if (!isConnectableProvider(provider)) return back("error=unsupported_provider");

  const session = await getSession();
  if (!session) return NextResponse.redirect(new URL("/login?next=/settings/connections", request.url));

  const result = await authedPost<{ authorization_url: string }>(
    `/connections/${provider}/start`,
    {},
    session.accessToken,
  );
  if (!result.ok) {
    const reason = result.status === 429 ? "rate_limited" : result.detail === "not_configured" ? "not_configured" : "start_failed";
    return back(`provider=${provider}&error=${reason}`);
  }

  const url = new URL(result.data.authorization_url);
  const state = url.searchParams.get("state");
  if (!state) return back(`provider=${provider}&error=start_failed`);

  // Bind the flow to this browser: the callback must present the same state.
  const response = NextResponse.redirect(url);
  response.headers.set("Cache-Control", "no-store");
  response.cookies.set(CONNECT_COOKIE, serializeConnectFlow({ provider, state }), oauthCookieOptions());
  return response;
}