"use server";

import { revalidatePath } from "next/cache";

import { isConnectableProvider } from "@/lib/connections";
import { authedDelete, authedGet, authedPut } from "@/lib/server/api";
import { getSession } from "@/lib/server/session";

export type DisconnectResult = { ok: true } | { ok: false; reason: "invalid" | "unauthorized" | "unavailable" };

export async function disconnectSource(provider: unknown): Promise<DisconnectResult> {
  const value = typeof provider === "string" ? provider : "";
  if (!isConnectableProvider(value)) return { ok: false, reason: "invalid" };

  const session = await getSession();
  if (!session) return { ok: false, reason: "unauthorized" };

  const result = await authedDelete(`/connections/${value}`, session.accessToken);
  if (result.ok || result.status === 404) {
    revalidatePath("/settings/connections");
    return { ok: true };
  }
  return { ok: false, reason: result.status === 401 ? "unauthorized" : "unavailable" };
}

export interface JiraSite {
  id: string;
  name: string;
  url: string;
}

export type JiraSitesResult =
  | { ok: true; sites: JiraSite[] }
  | { ok: false; reason: "unauthorized" | "not_connected" | "needs_reconnect" | "unavailable" };

/** The signed-in user's Jira sites, fetched live from Atlassian by the backend. */
export async function listJiraSites(): Promise<JiraSitesResult> {
  const session = await getSession();
  if (!session) return { ok: false, reason: "unauthorized" };

  const result = await authedGet<JiraSite[]>("/connections/jira/sites", session.accessToken);
  if (result.ok) return { ok: true, sites: result.data };
  if (result.status === 401) return { ok: false, reason: "unauthorized" };
  if (result.status === 404) return { ok: false, reason: "not_connected" };
  if (result.status === 409) return { ok: false, reason: "needs_reconnect" };
  return { ok: false, reason: "unavailable" };
}

export type ChooseSiteResult =
  | { ok: true }
  | { ok: false; reason: "invalid" | "unauthorized" | "unknown_site" | "unavailable" };

export async function chooseJiraSite(siteId: unknown): Promise<ChooseSiteResult> {
  if (typeof siteId !== "string" || siteId.length === 0 || siteId.length > 64) return { ok: false, reason: "invalid" };

  const session = await getSession();
  if (!session) return { ok: false, reason: "unauthorized" };

  // The backend only accepts a site the user's own Jira token can currently read.
  const result = await authedPut("/connections/jira/site", { site_id: siteId }, session.accessToken);
  if (result.ok) {
    revalidatePath("/settings/connections");
    return { ok: true };
  }
  if (result.status === 401) return { ok: false, reason: "unauthorized" };
  if (result.status === 400 && result.detail === "unknown_site") return { ok: false, reason: "unknown_site" };
  return { ok: false, reason: "unavailable" };
}
