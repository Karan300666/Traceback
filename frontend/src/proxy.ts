import { NextResponse, type NextRequest } from "next/server";

import { safeNextPath } from "@/lib/safe-redirect";
import { internalPost } from "@/lib/server/api";
import { verifyAccessToken } from "@/lib/server/jwt";
import { ACCESS_COOKIE, REFRESH_COOKIE, applyTokenCookies, clearTokenCookies, type TokenResponse } from "@/lib/server/session";

const PROTECTED_PREFIXES = ["/chat", "/settings", "/connect"];
const GUEST_ONLY = ["/login", "/signup", "/forgot-password", "/reset-password"];
const REFRESH_EARLY_SECONDS = 30;

type Resolution =
  | { status: "valid" }
  | { status: "refreshed"; tokens: TokenResponse }
  | { status: "none"; clear: boolean };

async function resolveSession(request: NextRequest): Promise<Resolution> {
  const access = request.cookies.get(ACCESS_COOKIE)?.value;
  const claims = access ? await verifyAccessToken(access) : null;
  if (claims && claims.exp - Date.now() / 1000 > REFRESH_EARLY_SECONDS) return { status: "valid" };

  const refresh = request.cookies.get(REFRESH_COOKIE)?.value;
  if (!refresh) return claims ? { status: "valid" } : { status: "none", clear: Boolean(access) };

  const ip = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || null;
  const result = await internalPost<TokenResponse>("/auth/refresh", { refresh_token: refresh }, { clientIp: ip });
  if (result.ok && (await verifyAccessToken(result.data.access_token))) {
    return { status: "refreshed", tokens: result.data };
  }

  if (claims) return { status: "valid" }; // refresh failed, but the current token still has a few seconds left
  // 401 means the refresh token is expired, revoked or reused. Anything else is temporary, so keep the cookies.
  return { status: "none", clear: !result.ok && result.status === 401 };
}




/** Pass refreshed tokens to this same request, so server components already see them. */
function forwardRefreshed(request: NextRequest, tokens: TokenResponse): Headers {
  request.cookies.set(ACCESS_COOKIE, tokens.access_token);
  if (tokens.refresh_token) request.cookies.set(REFRESH_COOKIE, tokens.refresh_token);
  const headers = new Headers(request.headers);
  headers.set("cookie", request.cookies.toString());
  return headers;
}

export async function proxy(request: NextRequest) {
  const { pathname, search, searchParams } = request.nextUrl;
  const session = await resolveSession(request);
  const signedIn = session.status !== "none";
  const isProtected = PROTECTED_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`));
  const isGuestOnly = GUEST_ONLY.includes(pathname);

  let response: NextResponse;
  if (isProtected && !signedIn) {
    const url = new URL("/login", request.url);
    url.searchParams.set("next", `${pathname}${search}`);
    response = NextResponse.redirect(url);
  } else if (isGuestOnly && signedIn) {
    const next = safeNextPath(searchParams.get("next")) ?? "/chat";
    response = NextResponse.redirect(new URL(next, request.url));
  } else if (session.status === "refreshed") {
    response = NextResponse.next({ request: { headers: forwardRefreshed(request, session.tokens) } });
  } else {
    response = NextResponse.next();
  }

    if (session.status === "refreshed") applyTokenCookies(response, session.tokens);
  if (session.status === "none" && session.clear) clearTokenCookies(response);
  return response;
}

export const config = {
    matcher: ["/chat/:path*", "/settings/:path*", "/connect/:path*", "/login", "/signup", "/forgot-password"],
};