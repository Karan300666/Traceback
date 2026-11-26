import "server-only";

import { jwtVerify } from "jose";

export interface AccessClaims {
  userId: string;
  sessionId: string | null;
  exp: number;
}

let key: Uint8Array | null = null;

function secret(): Uint8Array {
  if (!key) {
    const value = process.env.AUTH_SECRET;
    if (!value) throw new Error("AUTH_SECRET must be set on the server");
    key = new TextEncoder().encode(value);
  }
  return key;
}

/** Same rules as the backend: HS256 only, `sub` and `exp` required. */
export async function verifyAccessToken(token: string): Promise<AccessClaims | null> {
  try {
    const { payload } = await jwtVerify(token, secret(), {
      algorithms: ["HS256"],
      requiredClaims: ["sub", "exp"],
    });
    if (typeof payload.sub !== "string" || typeof payload.exp !== "number") return null;
    return {
      userId: payload.sub,
      sessionId: typeof payload.sid === "string" ? payload.sid : null,
      exp: payload.exp,
    };
  } catch {
    return null;
  }
}