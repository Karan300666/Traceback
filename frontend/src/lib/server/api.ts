import "server-only";

import { headers } from "next/headers";

export type ApiResult<T> =
  | { ok: true; status: number; data: T }
  | { ok: false; status: number; retryAfter?: number; detail?: string };

const TIMEOUT_MS = 10_000;

/**
 * The backend is down rather than refusing this request: unreachable or timed out (status 0),
 * or a gateway saying so (502, 503, 504). Not 401, 429 or other errors.
 */
export function isBackendDown(status: number): boolean {
  return status === 0 || status === 502 || status === 503 || status === 504;
}

function config() {
  const baseUrl = process.env.API_URL;
  const internalKey = process.env.INTERNAL_API_KEY;
  if (!baseUrl || !internalKey) {
    throw new Error("API_URL and INTERNAL_API_KEY must be set on the server");
  }
  return { baseUrl: baseUrl.replace(/\/$/, ""), internalKey };
}

async function requestClientIp(): Promise<string | null> {
  const h = await headers();
  return h.get("x-forwarded-for")?.split(",")[0]?.trim() || h.get("x-real-ip") || null;
}

async function send<T>(path: string, init: RequestInit): Promise<ApiResult<T>> {
  let response: Response;
  try {
    response = await fetch(`${config().baseUrl}${path}`, {
      ...init,
      cache: "no-store",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    return { ok: false, status: 0 };
  }

  if (!response.ok) {
    const retry = Number(response.headers.get("retry-after"));
    let detail: string | undefined;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // no JSON body
    }
    return {
      ok: false,
      status: response.status,
      retryAfter: Number.isFinite(retry) && retry > 0 ? retry : undefined,
      detail,
    };
  }

  if (response.status === 204) {
    return { ok: true, status: 204, data: undefined as T };
  }

  try {
    const data = (await response.json()) as T;
    return { ok: true, status: response.status, data };
  } catch {
    return { ok: false, status: response.status, detail: "Invalid JSON response" };
  }
}

/** POST to an internal endpoint. Never logs the body. */
export async function internalPost<T>(
  path: string,
  body: unknown,
  options: { clientIp?: string | null } = {},
): Promise<ApiResult<T>> {
  const ip = options.clientIp !== undefined ? options.clientIp : await requestClientIp();
  return send<T>(path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Internal-Key": config().internalKey,
      ...(ip ? { "X-Client-IP": ip } : {}),
    },
    body: JSON.stringify(body),
  });
}

/** GET as the signed-in user. */
export async function authedGet<T>(path: string, accessToken: string): Promise<ApiResult<T>> {
  return send<T>(path, { method: "GET", headers: { Authorization: `Bearer ${accessToken}` } });
}

/** POST as the signed-in user. */
export async function authedPost<T>(path: string, body: unknown, accessToken: string): Promise<ApiResult<T>> {
  return send<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` },
    body: JSON.stringify(body),
  });
}

/** PUT as the signed-in user. */
export async function authedPut<T>(path: string, body: unknown, accessToken: string): Promise<ApiResult<T>> {
  return send<T>(path, {
    method: "PUT",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` },
    body: JSON.stringify(body),
  });
}

/** DELETE as the signed-in user, with an optional JSON body. Never logs the body. */
export async function authedDelete<T>(path: string, accessToken: string, body?: unknown): Promise<ApiResult<T>> {
  if (body === undefined) {
    return send<T>(path, { method: "DELETE", headers: { Authorization: `Bearer ${accessToken}` } });
  }
  return send<T>(path, {
    method: "DELETE",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` },
    body: JSON.stringify(body),
  });
}


