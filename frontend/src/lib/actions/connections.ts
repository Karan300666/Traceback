"use server";

import { revalidatePath } from "next/cache";

import { isConnectableProvider } from "@/lib/connections";
import { authedDelete } from "@/lib/server/api";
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