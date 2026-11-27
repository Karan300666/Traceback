"use server";

import { isUuid } from "@/lib/chat/convert";
import { authedDelete, authedPost } from "@/lib/server/api";
import { fetchConversationPage } from "@/lib/server/conversations";
import { getSession } from "@/lib/server/session";
import type { ConversationPage } from "@/lib/types";

type Unavailable = { ok: false; reason: "unauthorized" | "unavailable" | "rate_limited"; retryAfter?: number };

export type TicketResult = { ok: true; ticket: string } | Unavailable;

/**
 * A one-time WebSocket ticket for the signed-in user. The access token stays on the server;
 * only the short-lived ticket goes to the browser.
 */
export async function getWsTicket(): Promise<TicketResult> {
  const session = await getSession();
  if (!session) return { ok: false, reason: "unauthorized" };

  const result = await authedPost<{ ticket: string; expires_in: number }>("/ws/ticket", {}, session.accessToken);
  if (result.ok) return { ok: true, ticket: result.data.ticket };
  if (result.status === 401) return { ok: false, reason: "unauthorized" };
  if (result.status === 429) return { ok: false, reason: "rate_limited", retryAfter: result.retryAfter };
  return { ok: false, reason: "unavailable" };
}

export type ConversationPageResult = { ok: true; page: ConversationPage } | Unavailable;

export async function listConversations(cursor: unknown): Promise<ConversationPageResult> {
  const session = await getSession();
  if (!session) return { ok: false, reason: "unauthorized" };

  const value = typeof cursor === "string" && cursor.length > 0 && cursor.length <= 200 ? cursor : null;
  const result = await fetchConversationPage(session, value);
  if (result.status === "ok") return { ok: true, page: result.data };
  return { ok: false, reason: result.status === "unauthorized" ? "unauthorized" : "unavailable" };
}

export type DeleteConversationResult = { ok: true } | { ok: false; reason: "invalid" | "unauthorized" | "unavailable" };

export async function deleteConversation(conversationId: unknown): Promise<DeleteConversationResult> {
  if (!isUuid(conversationId)) return { ok: false, reason: "invalid" };

  const session = await getSession();
  if (!session) return { ok: false, reason: "unauthorized" };

  const result = await authedDelete(`/conversations/${conversationId}`, session.accessToken);
  // 404: already gone, or not this user's. Either way it is not in their list any more.
  if (result.ok || result.status === 404) return { ok: true };
  return { ok: false, reason: result.status === 401 ? "unauthorized" : "unavailable" };
}
