"use client";

import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";

import { listConversations } from "@/lib/actions/conversations";
import { CHAT_MESSAGES, MESSAGES } from "@/lib/messages";
import { notify } from "@/lib/notify";
import { goToSessionEnded } from "@/lib/session-ended";
import type { ConversationPage, ConversationSummary } from "@/lib/types";

interface ConversationsValue {
  items: ConversationSummary[];
  hasMore: boolean;
  loading: boolean;
  /** The first page could not be loaded. */
  failed: boolean;
  loadMore: () => void;
  reload: () => void;
  remove: (id: string) => void;
  /**
   * Move a conversation to the top as the most recently active, or add it when its title is
   * given (a chat that just started).
   */
  touch: (conversation: Pick<ConversationSummary, "id"> & Partial<ConversationSummary>) => void;
}

const ConversationsContext = createContext<ConversationsValue | null>(null);

export function useConversations(): ConversationsValue {
  const value = useContext(ConversationsContext);
  if (!value) throw new Error("useConversations must be used inside ConversationsProvider");
  return value;
}

/** The user's conversations, newest activity first, shared by the sidebar and command palette. */
export function ConversationsProvider({
  initialPage,
  children,
}: {
  initialPage: ConversationPage | null;
  children: ReactNode;
}) {
  const [items, setItems] = useState<ConversationSummary[]>(initialPage?.items ?? []);
  const [cursor, setCursor] = useState<string | null>(initialPage?.next_cursor ?? null);
  const [failed, setFailed] = useState(initialPage === null);
  const [loading, setLoading] = useState(false);
  const inFlight = useRef(false);

  const fetchPage = useCallback(async (from: string | null, replace: boolean) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setLoading(true);
    try {
      const result = await listConversations(from);
      if (result.ok) {
        setItems((current) => {
          if (replace) return result.page.items;
          const known = new Set(current.map((c) => c.id));
          return [...current, ...result.page.items.filter((c) => !known.has(c.id))];
        });
        setCursor(result.page.next_cursor);
        setFailed(false);
      } else if (result.reason === "unauthorized") {
        goToSessionEnded();
      } else {
        notify.error(CHAT_MESSAGES.conversationsUnavailable);
      }
    } catch {
      notify.error(MESSAGES.unreachable);
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }, []);

  const loadMore = useCallback(() => {
    if (cursor) void fetchPage(cursor, false);
  }, [cursor, fetchPage]);

  const reload = useCallback(() => void fetchPage(null, true), [fetchPage]);

  const remove = useCallback((id: string) => {
    setItems((current) => current.filter((c) => c.id !== id));
  }, []);

  const touch = useCallback<ConversationsValue["touch"]>((conversation) => {
    const now = new Date().toISOString();
    setItems((current) => {
      const existing = current.find((c) => c.id === conversation.id);
      // An older conversation not loaded yet: its title is unknown, so leave the list alone.
      if (!existing && conversation.title === undefined) return current;
      const merged: ConversationSummary = {
        title: null,
        summary: null,
        created_at: now,
        ...existing,
        ...conversation,
        updated_at: now,
      };
      return [merged, ...current.filter((c) => c.id !== conversation.id)];
    });
  }, []);

  const value = useMemo(
    () => ({ items, hasMore: cursor !== null, loading, failed, loadMore, reload, remove, touch }),
    [items, cursor, loading, failed, loadMore, reload, remove, touch],
  );

  return <ConversationsContext.Provider value={value}>{children}</ConversationsContext.Provider>;
}
