"use client";

import { LoaderCircle, MessageSquare, Trash2 } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, useSyncExternalStore, useTransition } from "react";

import { ConversationListSkeleton } from "@/components/chat/skelettons";
import { useConversations } from "@/components/conversations/conversations-provider";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import {
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarMenu,
  SidebarMenuAction,
  SidebarMenuButton,
  SidebarMenuItem,
} from "@/components/ui/sidebar";
import { deleteConversation } from "@/lib/actions/conversations";
import { conversationLabel } from "@/lib/chat/convert";
import { CHAT_MESSAGES, MESSAGES } from "@/lib/messages";
import { notify } from "@/lib/notify";
import { goToSessionEnded } from "@/lib/session-ended";
import type { ConversationSummary } from "@/lib/types";

// ---------- "now", for date groups (ticks once a minute; null while rendering on the server) ----------

const MINUTE = 60_000;
const subscribeToMinutes = (onChange: () => void) => {
  const id = window.setInterval(onChange, MINUTE);
  return () => window.clearInterval(id);
};
const currentMinute = () => Math.floor(Date.now() / MINUTE) * MINUTE;
const noTimeOnServer = () => null;

const DAY = 86_400_000;

function groupLabel(updatedAt: string, now: number | null): string {
  if (now === null) return "Recent";
  const startOfToday = new Date(now);
  startOfToday.setHours(0, 0, 0, 0);
  const time = new Date(updatedAt).getTime();
  if (time >= startOfToday.getTime()) return "Today";
  if (time >= startOfToday.getTime() - DAY) return "Yesterday";
  if (time >= startOfToday.getTime() - 7 * DAY) return "Previous 7 days";
  if (time >= startOfToday.getTime() - 30 * DAY) return "Previous 30 days";
  return "Older";
}

/** Items arrive newest first, so groups come out in order too. */
function groupByDate(items: ConversationSummary[], now: number | null) {
  const groups: { label: string; items: ConversationSummary[] }[] = [];
  for (const item of items) {
    const label = groupLabel(item.updated_at, now);
    const last = groups.at(-1);
    if (last && last.label === label) last.items.push(item);
    else groups.push({ label, items: [item] });
  }
  return groups;
}

export function ConversationList() {
  const { items, hasMore, loading, failed, loadMore, reload, remove } = useConversations();
  const pathname = usePathname();
  const router = useRouter();
  const [target, setTarget] = useState<ConversationSummary | null>(null);
  const [deleting, startDelete] = useTransition();
  const now = useSyncExternalStore(subscribeToMinutes, currentMinute, noTimeOnServer);
  const sentinel = useRef<HTMLDivElement>(null);

  // Load the next page when the end of the list scrolls into view (like ChatGPT and Claude).
  // Re-created when items change, so a short list keeps loading until it fills the panel.
  useEffect(() => {
    const element = sentinel.current;
    if (!element || !hasMore) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) loadMore();
      },
      { rootMargin: "240px" },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [hasMore, loadMore, items.length]);

  function confirmDelete() {
    if (!target) return;
    const { id } = target;
    startDelete(async () => {
      try {
        const result = await deleteConversation(id);
        if (result.ok) {
          remove(id);
          setTarget(null);
          notify.success(CHAT_MESSAGES.deleted);
          if (pathname === `/chat/${id}`) router.replace("/chat");
        } else if (result.reason === "unauthorized") {
          goToSessionEnded();
        } else {
          notify.error(CHAT_MESSAGES.deleteFailed);
        }
      } catch {
        notify.error(MESSAGES.unreachable);
      }
    });
  }

  if (failed && items.length === 0) {
    return (
      <div className="space-y-2 px-4 py-2 text-xs text-muted-foreground">
        <p>{CHAT_MESSAGES.conversationsUnavailable}</p>
        <button type="button" className="underline underline-offset-4" onClick={reload} disabled={loading}>
          {loading ? "Loading…" : "Try again"}
        </button>
      </div>
    );
  }

  if (items.length === 0) {
    return (
      <SidebarGroup>
        <SidebarGroupContent>
          <SidebarMenu>
            {loading ? (
              <ConversationListSkeleton rows={3} />
            ) : (
              <p className="px-2 py-1 text-xs text-muted-foreground">No conversations yet.</p>
            )}
          </SidebarMenu>
        </SidebarGroupContent>
      </SidebarGroup>
    );
  }

  return (
    <>
      {groupByDate(items, now).map((group) => (
        <SidebarGroup key={group.label} className="py-1">
          {/* Stays visible while its conversations scroll underneath. */}
          <SidebarGroupLabel className="sticky top-0 z-10 bg-sidebar">{group.label}</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {group.items.map((conversation) => {
                const label = conversationLabel(conversation);
                return (
                  <SidebarMenuItem key={conversation.id}>
                    <SidebarMenuButton
                      isActive={pathname === `/chat/${conversation.id}`}
                      render={<Link href={`/chat/${conversation.id}`} />}
                      title={label}
                    >
                      <MessageSquare />
                      <span className="truncate">{label}</span>
                    </SidebarMenuButton>
                    <SidebarMenuAction showOnHover aria-label={`Delete ${label}`} onClick={() => setTarget(conversation)}>
                      <Trash2 />
                    </SidebarMenuAction>
                  </SidebarMenuItem>
                );
              })}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      ))}

      <div ref={sentinel} aria-hidden="true" className="h-px shrink-0" />
      {loading && (
        <p role="status" className="flex items-center gap-2 px-4 py-2 text-xs text-muted-foreground">
          <LoaderCircle className="size-3.5 animate-spin motion-reduce:animate-none" />
          Loading older conversations…
        </p>
      )}

      <AlertDialog
        open={target !== null}
        onOpenChange={(open) => {
          if (!open && !deleting) setTarget(null);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this conversation?</AlertDialogTitle>
            <AlertDialogDescription>
              “{target ? conversationLabel(target) : ""}” and all of its messages will be deleted. This cannot be
              undone. What Traceback has learned about you is kept.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={deleting}>Cancel</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={confirmDelete} disabled={deleting}>
              {deleting ? "Deleting…" : "Delete"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
