import "server-only";

import { createHash, randomBytes, timingSafeEqual } from "node:crypto";

const PREFIX = process.env.NODE_ENV === "production" ? "__Host-" : "";
export const OAUTH_COOKIE = `${PREFIX}tb_oauth`;
const FLOW_MAX_AGE = 600; // 10 minutes to finish signing in at Google

export interface OAuthFlow {
  state: string;
  verifier: string;
  nonce: string;
  next: string | null;
}

const random = (bytes: number) => randomBytes(bytes).toString("base64url");

export function newOAuthFlow(next: string | null): { flow: OAuthFlow; challenge: string } {
  const verifier = random(48);
  return {
    flow: { state: random(24), verifier, nonce: random(24), next },
    challenge: createHash("sha256").update(verifier).digest("base64url"),
  };
}

export function serializeFlow(flow: OAuthFlow): string {
  return Buffer.from(JSON.stringify(flow)).toString("base64url");
}

export function readFlow(value: string | undefined): OAuthFlow | null {
  if (!value) return null;
  try {
    const data = JSON.parse(Buffer.from(value, "base64url").toString("utf8")) as Partial<OAuthFlow>;
    if (typeof data.state !== "string" || typeof data.verifier !== "string" || typeof data.nonce !== "string") {
      return null;
    }
    return { state: data.state, verifier: data.verifier, nonce: data.nonce, next: typeof data.next === "string" ? data.next : null };
  } catch {
    return null;
  }
}

export function safeEqual(a: string, b: string): boolean {
  const left = Buffer.from(a);
  const right = Buffer.from(b);
  return left.length === right.length && timingSafeEqual(left, right);
}

export function oauthCookieOptions(maxAge = FLOW_MAX_AGE) {
  return {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax" as const, // sent on the top-level redirect back from Google
    path: "/",
    maxAge,
  };
}

export const CONNECT_COOKIE = `${PREFIX}tb_connect`;

export interface ConnectFlow {
  provider: string;
  state: string;
}

export function serializeConnectFlow(flow: ConnectFlow): string {
  return Buffer.from(JSON.stringify(flow)).toString("base64url");
}

export function readConnectFlow(value: string | undefined): ConnectFlow | null {
  if (!value) return null;
  try {
    const data = JSON.parse(Buffer.from(value, "base64url").toString("utf8")) as Partial<ConnectFlow>;
    return typeof data.provider === "string" && typeof data.state === "string"
      ? { provider: data.provider, state: data.state }
      : null;
  } catch {
    return null;
  }
}