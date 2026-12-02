import "server-only";

import { cache } from "react";

import { authedGet, isBackendDown } from "@/lib/server/api";
import { getSession } from "@/lib/server/session";

export interface CurrentUser {
  id: string;
  email: string;
  name: string;
}

export interface CurrentUser {
  id: string;
  email: string;
  name: string;
  has_password: boolean;
  google_linked: boolean;
}

export type CurrentUserResult =
  | { status: "ok"; user: CurrentUser }
  | { status: "unauthorized" }
  /** down: the backend is unreachable or answered 502/503/504 (see isBackendDown). */
  | { status: "unavailable"; down: boolean };

export const getCurrentUser = cache(async (): Promise<CurrentUserResult> => {
  const session = await getSession();
  if (!session) return { status: "unauthorized" };
  const result = await authedGet<CurrentUser>("/auth/me", session.accessToken);
  if (result.ok) return { status: "ok", user: result.data };
  return result.status === 401
    ? { status: "unauthorized" }
    : { status: "unavailable", down: isBackendDown(result.status) };
});