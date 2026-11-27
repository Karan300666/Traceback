"use client";

import { LoaderCircle, MessageSquare, Trash2 } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, useTransition } from "react";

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

export function ConversationList() {
  const { items, hasMore, loading, failed, loadMore, reload, remove } = useConversations();
  const pathname = usePathname();
  const router = useRouter();
  const [target, setTarget] = useState<ConversationSummary | null>(null);
  const [deleting, startDelete] = useTransition();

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
      <div className="space-y-2 px-2 py-1 text-xs text-muted-foreground">
        <p>{CHAT_MESSAGES.conversationsUnavailable}</p>
        <button type="button" className="underline underline-offset-4" onClick={reload} disabled={loading}>
          {loading ? "Loading…" : "Try again"}
        </button>
      </div>
    );
  }

  return (
    <>
      <SidebarMenu>
        {items.length === 0 && loading && <ConversationListSkeleton rows={3} />}
        {items.length === 0 && !loading && (
          <p className="px-2 py-1 text-xs text-muted-foreground">No conversations yet.</p>
        )}
        {items.map((conversation) => {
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
        {hasMore && (
          <SidebarMenuItem>
            <SidebarMenuButton onClick={loadMore} disabled={loading} className="text-muted-foreground">
              {loading && <LoaderCircle className="animate-spin motion-reduce:animate-none" />}
              <span>{loading ? "Loading…" : "Load more"}</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        )}
      </SidebarMenu>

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
