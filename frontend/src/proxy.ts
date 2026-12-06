import { NextResponse, type NextRequest } from "next/server";

import { safeNextPath } from "@/lib/safe-redirect";
import { buildCsp, CSP_REPORT_GROUP, CSP_REPORT_PATH, cspHeaderName, generateNonce, isReportOnly } from "@/lib/security/csp";
import { internalPost, isBackendDown } from "@/lib/server/api";
import { verifyAccessToken } from "@/lib/server/jwt";
import { ACCESS_COOKIE, REFRESH_COOKIE, applyTokenCookies, clearTokenCookies, type TokenResponse } from "@/lib/server/session";
import { PATH_HEADER, unavailableUrl } from "@/lib/unavailable";

const PROTECTED_PREFIXES = ["/chat", "/settings", "/connect"];
const APP_PAGE_PREFIXES = ["/chat", "/settings"];
const GUEST_ONLY = ["/login", "/signup", "/forgot-password", "/reset-password"];
const REFRESH_EARLY_SECONDS = 30;

/**
 * The paths whose session is checked and silently refreshed here: exactly the proxy's matcher
 * before the CSP widened it to every page. Other pages only get the CSP, never a refresh.
 */
const SESSION_PREFIXES = ["/chat", "/settings", "/connect"];
const SESSION_EXACT = ["/login", "/signup", "/forgot-password"];

function checksSession(pathname: string): boolean {
  return SESSION_EXACT.includes(pathname) || SESSION_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}

interface Csp {
  nonce: string;
  header: string;
  value: string;
}

function contentSecurityPolicy(): Csp {
  const nonce = generateNonce();
  const env = process.env.NODE_ENV;
  return {
    nonce,
    header: cspHeaderName(isReportOnly(process.env.CSP_REPORT_ONLY)),
    value: buildCsp({
      nonce,
      isDev: env === "development",
      isProduction: env === "production",
      wsUrl: process.env.NEXT_PUBLIC_WS_URL,
    }),
  };
}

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
 * set here so a client cannot supply its own), refreshed tokens, so server components already
 * see them, and the CSP with its nonce: Next.js reads the nonce from the request's CSP header
 * and adds it to its own scripts; x-nonce is for our code (the root layout).
 */
function forwardHeaders(request: NextRequest, tokens: TokenResponse | null, csp: Csp): Headers {
  if (tokens) {
    request.cookies.set(ACCESS_COOKIE, tokens.access_token);
    if (tokens.refresh_token) request.cookies.set(REFRESH_COOKIE, tokens.refresh_token);
  }
  const headers = new Headers(request.headers);
  if (tokens) headers.set("cookie", request.cookies.toString());
  headers.set(PATH_HEADER, `${request.nextUrl.pathname}${request.nextUrl.search}`);
  headers.set("x-nonce", csp.nonce);
  headers.set(csp.header, csp.value);
  return headers;
}

export async function proxy(request: NextRequest) {
  const csp = contentSecurityPolicy();
  const response = checksSession(request.nextUrl.pathname)
    ? await withSession(request, csp)
    : NextResponse.next({ request: { headers: forwardHeaders(request, null, csp) } });
  response.headers.set(csp.header, csp.value);
  response.headers.set("Reporting-Endpoints", `${CSP_REPORT_GROUP}="${CSP_REPORT_PATH}"`);
  return response;
}

/** Session check and silent refresh, unchanged, for the paths of checksSession. */
async function withSession(request: NextRequest, csp: Csp): Promise<NextResponse> {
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
    response = NextResponse.next({ request: { headers: forwardHeaders(request, tokens, csp) } });
  }

  if (session.status === "refreshed") applyTokenCookies(response, session.tokens);
  if (session.status === "none" && session.clear) clearTokenCookies(response);
  return response;
}

export const config = {
  // Every page and route, so each response carries the CSP. Skipped: build assets, image
  // optimisation, the favicon and files in public/ (anything with a file extension).
  matcher: ["/((?!_next/static|_next/image|favicon\\.ico|.*\\.[a-zA-Z0-9]+$).*)"],
};