import "server-only";

import { toChatMessage } from "@/lib/chat/convert";
import { authedGet, isBackendDown } from "@/lib/server/api";
import type { Session } from "@/lib/server/session";
import type { ChatMessage, ConversationPage, MessagePage } from "@/lib/types";

export const CONVERSATION_PAGE_SIZE = 20;
const MESSAGE_PAGE_SIZE = 100;
const MAX_MESSAGE_PAGES = 10; // 1,000 messages

export type LoadResult<T> =
  | { status: "ok"; data: T }
  | { status: "unauthorized" }
  | { status: "not_found" }
  /** down: the backend is unreachable or answered 502/503/504 (see isBackendDown). */
  | { status: "unavailable"; down: boolean; retryAfter?: number };

function failure(status: number, retryAfter?: number): Exclude<LoadResult<never>, { status: "ok" }> {
  if (status === 401) return { status: "unauthorized" };
  if (status === 404) return { status: "not_found" };
  return { status: "unavailable", down: isBackendDown(status), retryAfter };
}

export async function fetchConversationPage(
  session: Session,
  cursor: string | null,
): Promise<LoadResult<ConversationPage>> {
  const params = new URLSearchParams({ limit: String(CONVERSATION_PAGE_SIZE) });
  if (cursor) params.set("cursor", cursor);
  const result = await authedGet<ConversationPage>(`/conversations?${params}`, session.accessToken);
  return result.ok ? { status: "ok", data: result.data } : failure(result.status, result.retryAfter);
}

export interface ConversationHistory {
  messages: ChatMessage[];
  /** More than the page cap exists; only the oldest messages were loaded. */
  truncated: boolean;
}

/** The whole conversation, oldest first (the API pages oldest first). */
export async function fetchConversationHistory(
  session: Session,
  conversationId: string,
): Promise<LoadResult<ConversationHistory>> {
  const messages: ChatMessage[] = [];
  let cursor: string | null = null;
  for (let page = 0; page < MAX_MESSAGE_PAGES; page++) {
    const params = new URLSearchParams({ limit: String(MESSAGE_PAGE_SIZE) });
    if (cursor) params.set("cursor", cursor);
    const result = await authedGet<MessagePage>(
      `/conversations/${encodeURIComponent(conversationId)}/messages?${params}`,
      session.accessToken,
    );
    if (!result.ok) return failure(result.status, result.retryAfter);
    messages.push(...result.data.items.map(toChatMessage));
    cursor = result.data.next_cursor;
    if (!cursor) return { status: "ok", data: { messages, truncated: false } };
  }
  return { status: "ok", data: { messages, truncated: true } };
}
