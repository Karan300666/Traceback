import { NextResponse, type NextRequest } from "next/server";

import { ACCESS_COOKIE, cookieOptions, REFRESH_COOKIE, clearTokenCookies } from "@/lib/server/session";

export function GET(request: NextRequest) {
  const response = NextResponse.redirect(new URL("/login?reason=session_ended", request.url));
  clearTokenCookies(response);
  return response;
}