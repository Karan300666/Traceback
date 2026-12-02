import { NextResponse, type NextRequest } from "next/server";

import { safeNextPath } from "@/lib/safe-redirect";
import { internalPost, isBackendDown } from "@/lib/server/api";
import { verifyAccessToken } from "@/lib/server/jwt";
import { ACCESS_COOKIE, REFRESH_COOKIE, applyTokenCookies, clearTokenCookies, type TokenResponse } from "@/lib/server/session";
import { PATH_HEADER, unavailableUrl } from "@/lib/unavailable";

const PROTECTED_PREFIXES = ["/chat", "/settings", "/connect"];
const APP_PAGE_PREFIXES = ["/chat", "/settings"];
const GUEST_ONLY = ["/login", "/signup", "/forgot-password", "/reset-password"];
const REFRESH_EARLY_SECONDS = 30;

type Resolution =
  | { status: "valid" }
  | { status: "refreshed"; tokens: TokenResponse }
  /** down: the refresh could not reach the backend, so we do not know whether the session ended. */
  | { status: "none"; clear: boolean; down?: boolean };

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
  return { status: "none", clear: !result.ok && result.status === 401, down: !result.ok && isBackendDown(result.status) };
}




/**
 * Headers for the request the app renders: the page's path (for redirectToUnavailable, always
 * set here so a client cannot supply its own) and refreshed tokens, so server components
 * already see them.
 */
function forwardHeaders(request: NextRequest, tokens: TokenResponse | null): Headers {
  if (tokens) {
    request.cookies.set(ACCESS_COOKIE, tokens.access_token);
    if (tokens.refresh_token) request.cookies.set(REFRESH_COOKIE, tokens.refresh_token);
  }
  const headers = new Headers(request.headers);
  if (tokens) headers.set("cookie", request.cookies.toString());
  headers.set(PATH_HEADER, `${request.nextUrl.pathname}${request.nextUrl.search}`);
  return headers;
}

export async function proxy(request: NextRequest) {
  const { pathname, search, searchParams } = request.nextUrl;
  const session = await resolveSession(request);
  const signedIn = session.status !== "none";
  const isProtected = PROTECTED_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`));
  const isGuestOnly = GUEST_ONLY.includes(pathname);

  // App pages only: /connect/* starts an OAuth flow, which should not be replayed on return.
  const isAppPage = APP_PAGE_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`));

  let response: NextResponse;
  if (isAppPage && session.status === "none" && session.down) {
    // The refresh could not reach the backend: the session may be fine, so do not ask for a sign-in.
    response = NextResponse.redirect(new URL(unavailableUrl(`${pathname}${search}`), request.url));
  } else if (isProtected && !signedIn) {
    const url = new URL("/login", request.url);
    url.searchParams.set("next", `${pathname}${search}`);
    response = NextResponse.redirect(url);
  } else if (isGuestOnly && signedIn) {
    const next = safeNextPath(searchParams.get("next")) ?? "/chat";
    response = NextResponse.redirect(new URL(next, request.url));
  } else {
    const tokens = session.status === "refreshed" ? session.tokens : null;
    response = NextResponse.next({ request: { headers: forwardHeaders(request, tokens) } });
  }

    if (session.status === "refreshed") applyTokenCookies(response, session.tokens);
  if (session.status === "none" && session.clear) clearTokenCookies(response);
  return response;
}

export const config = {
    matcher: ["/chat/:path*", "/settings/:path*", "/connect/:path*", "/login", "/signup", "/forgot-password"],
};