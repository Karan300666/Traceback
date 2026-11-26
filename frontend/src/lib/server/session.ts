import "server-only";

import { cookies } from "next/headers";
import { cache } from "react";

import { verifyAccessToken } from "@/lib/server/jwt";
import type { NextResponse } from "next/server";

const COOKIE_PREFIX = process.env.NODE_ENV === "production" ? "__Host-" : "";
export const ACCESS_COOKIE = `${COOKIE_PREFIX}tb_access`;
export const REFRESH_COOKIE = `${COOKIE_PREFIX}tb_refresh`;

/** What /auth/login, /auth/refresh and /auth/verify-email return. */
export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  refresh_token: string | null;
  refresh_expires_in: number | null;
}

export function cookieOptions(maxAge: number) {
  return {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax" as const,
    path: "/",
    maxAge,
  };
}

export async function setSessionCookies(tokens: TokenResponse): Promise<void> {
  const jar = await cookies();
  jar.set(ACCESS_COOKIE, tokens.access_token, cookieOptions(tokens.expires_in));
  // In the refresh grace window the backend sends no new refresh token; keep the current one.
  if (tokens.refresh_token && tokens.refresh_expires_in) {
    jar.set(REFRESH_COOKIE, tokens.refresh_token, cookieOptions(tokens.refresh_expires_in));
  }
}

export async function clearSessionCookies(): Promise<void> {
  const jar = await cookies();
  jar.set(ACCESS_COOKIE, "", cookieOptions(0));
  jar.set(REFRESH_COOKIE, "", cookieOptions(0));
}

export interface Session {
  userId: string;
  sessionId: string | null;
  accessToken: string;
}

/** The verified session for this request, or null. Cached per request. */
export const getSession = cache(async (): Promise<Session | null> => {
  const token = (await cookies()).get(ACCESS_COOKIE)?.value;
  if (!token) return null;
  const claims = await verifyAccessToken(token);
  return claims ? { userId: claims.userId, sessionId: claims.sessionId, accessToken: token } : null;
});

export function applyTokenCookies(response: NextResponse, tokens: TokenResponse): void {
  response.cookies.set(ACCESS_COOKIE, tokens.access_token, cookieOptions(tokens.expires_in));
  if (tokens.refresh_token && tokens.refresh_expires_in) {
    response.cookies.set(REFRESH_COOKIE, tokens.refresh_token, cookieOptions(tokens.refresh_expires_in));
  }
}

export function clearTokenCookies(response: NextResponse): void {
  response.cookies.set(ACCESS_COOKIE, "", cookieOptions(0));
  response.cookies.set(REFRESH_COOKIE, "", cookieOptions(0));
}