import "server-only";

import { cache } from "react";

import { authedGet } from "@/lib/server/api";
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
  | { status: "unavailable" };

export const getCurrentUser = cache(async (): Promise<CurrentUserResult> => {
  const session = await getSession();
  if (!session) return { status: "unauthorized" };
  const result = await authedGet<CurrentUser>("/auth/me", session.accessToken);
  if (result.ok) return { status: "ok", user: result.data };
  return result.status === 401 ? { status: "unauthorized" } : { status: "unavailable" };
});