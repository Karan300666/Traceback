import { NextResponse, type NextRequest } from "next/server";

import { isConnectableProvider } from "@/lib/connections";
import { authedPost } from "@/lib/server/api";
import { CONNECT_COOKIE, oauthCookieOptions, readConnectFlow, safeEqual } from "@/lib/server/oauth";
import { getSession } from "@/lib/server/session";

export async function GET(request: NextRequest, { params }: { params: Promise<{ provider: string }> }) {
  const { provider } = await params;
  const finish = (query: string) => {
    const response = NextResponse.redirect(
      new URL(`/settings/connections?provider=${encodeURIComponent(provider)}&${query}`, request.url),
    );
    response.cookies.set(CONNECT_COOKIE, "", oauthCookieOptions(0));
    return response;
  };

  if (!isConnectableProvider(provider)) return finish("error=unsupported_provider");

  const query = request.nextUrl.searchParams;
  if (query.get("error")) return finish(query.get("error") === "access_denied" ? "error=denied" : "error=token_exchange_failed");

  const flow = readConnectFlow(request.cookies.get(CONNECT_COOKIE)?.value);
  const code = query.get("code");
  const state = query.get("state");
  if (!flow || flow.provider !== provider || !code || !state || !safeEqual(state, flow.state)) {
    return finish("error=invalid_state");
  }

  const session = await getSession();
  if (!session) return finish("error=session");

  // The backend checks that this user is the one who started the flow.
  const result = await authedPost(`/connections/${provider}/complete`, { code, state }, session.accessToken);
  if (!result.ok) {
    const reason = result.status === 429 ? "rate_limited" : (result.detail ?? "token_exchange_failed");
    return finish(`error=${encodeURIComponent(reason)}`);
  }
  return finish("status=connected");
}