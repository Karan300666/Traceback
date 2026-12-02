"use client";

import { Info, LoaderCircle, MonitorSmartphone, PlugZap, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Fragment, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { ChatComposer } from "@/components/chat/chat-composer";
import { useChatSocket } from "@/components/chat/chat-socket-provider";
import { ChatEmptyState } from "@/components/chat/empty-state";
import { MessageView } from "@/components/chat/message-view";
import { TurnStatus } from "@/components/chat/turn-status";
import { useConversations } from "@/components/conversations/conversations-provider";
import { FadeIn } from "@/components/motion/fade-in";
import { Button } from "@/components/ui/button";
import { ChatSession, canSend } from "@/lib/chat/chat-session";
import type { SocketStatus } from "@/lib/chat/chat-socket";
import { makeTitle } from "@/lib/chat/convert";
import { CHAT_MESSAGES } from "@/lib/messages";
import type { ChatMessage } from "@/lib/types";
import { unavailableUrl } from "@/lib/unavailable";

interface ChatScreenProps {
    /** null on /chat (a new conversation). */
    conversationId: string | null;
    initialMessages: ChatMessage[];
    /** History was longer than what the server loaded. */
    truncated?: boolean;
}

export function ChatScreen({ conversationId, initialMessages, truncated = false }: ChatScreenProps) {
    const router = useRouter();
    const pathname = usePathname();
    const { status, ask, reconnect, configured } = useChatSocket();
    const { touch, remove } = useConversations();

    const createSession = () =>
        new ChatSession(conversationId, initialMessages, {
            ask,
            onConversationStarted: (id, question) => {
                // Show the conversation's own URL without reloading or remounting this view.
                window.history.replaceState(null, "", `/chat/${id}`);
                touch({ id, title: makeTitle(question) });
            },
            onAnswered: (id) => touch({ id }),
            onConversationMissing: (id) => {
                if (id) remove(id);
                router.replace("/chat");
            },
        });

    const [session, setSession] = useState(createSession);

    // A new chat whose URL became /chat/[id] stays mounted; going back to /chat ("New chat",
    // or deleting it) must start over. Adjusting state during render, as React recommends.
    const [previousPath, setPreviousPath] = useState(pathname);
    if (pathname !== previousPath) {
        setPreviousPath(pathname);
        if (conversationId === null && pathname === "/chat") setSession(createSession());
    }

    useEffect(() => {
        session.attach();
        return () => session.dispose();
    }, [session]);

    const snapshot = useSyncExternalStore(session.subscribe, session.getSnapshot, session.getSnapshot);
    const { messages, turns } = snapshot;

    const bottom = useRef<HTMLDivElement>(null);
    const activity = messages.length + Object.values(turns).map((t) => t.phase).join();
    useEffect(() => {
        bottom.current?.scrollIntoView({ block: "end", behavior: "smooth" });
    }, [activity]);

    // One question at a time: Send stays off until the current answer arrives or fails.
    const answering = !canSend(snapshot);
    const blocked = status === "replaced" || !configured;
    const hint = !configured ? CHAT_MESSAGES.notConfigured : answering ? CHAT_MESSAGES.waitForAnswer : null;

    return (
        <div className="flex min-h-0 flex-1 flex-col">
            <div className="flex-1 overflow-y-auto">
                {messages.length === 0 ? (
                    <ChatEmptyState onSelect={blocked ? undefined : session.send} />
                ) : (
                    <div className="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-6">
                        {truncated && (
                            <p className="flex items-center gap-2 text-xs text-muted-foreground">
                                <Info className="size-3.5" />
                                This conversation is long, so only its first 1,000 messages are shown.
                            </p>
                        )}
                        {messages.map((message) => {
                            const turn = message.role === "user" ? turns[message.id] : undefined;
                            return (
                                <Fragment key={message.id}>
                                    <FadeIn>
                                        <MessageView message={message} />
                                    </FadeIn>
                                    {turn && <TurnStatus turn={turn} onRetry={() => session.retry(message.id)} />}
                                </Fragment>
                            );
                        })}
                        <div ref={bottom} />
                    </div>
                )}
            </div>
            <ConnectionBanner status={status} configured={configured} onReconnect={reconnect} pathname={pathname} />
            <ChatComposer onSend={session.send} disabled={blocked || answering} hint={hint} />
        </div>
    );
}

function ConnectionBanner({
    status,
    configured,
    onReconnect,
    pathname,
}: {
    status: SocketStatus;
    configured: boolean;
    onReconnect: () => void;
    pathname: string;
}) {
    if (!configured) return null;

    let icon = <LoaderCircle className="size-4 animate-spin motion-reduce:animate-none" />;
    let text: string;
    let action: string | null = null;
    let statusLink = false;
    if (status === "reconnecting") {
        text = CHAT_MESSAGES.reconnecting;
    } else if (status === "replaced") {
        icon = <MonitorSmartphone className="size-4" />;
        text = CHAT_MESSAGES.openElsewhere;
        action = "Use here";
    } else if (status === "failed") {
        icon = <TriangleAlert className="size-4 text-destructive" />;
        text = CHAT_MESSAGES.cannotConnect;
        action = "Try again";
    } else if (status === "unreachable") {
        icon = <PlugZap className="size-4 text-destructive" />;
        text = CHAT_MESSAGES.unreachable;
        action = "Try again";
        statusLink = true;
    } else {
        return null; // connecting, open, idle (reconnects on the next question) and stopped are quiet
    }

    return (
        <div role="status" className="shrink-0 px-4">
            <div className="mx-auto flex max-w-3xl items-center gap-2 rounded-xl border bg-muted/50 px-3 py-2 text-sm">
                {icon}
                <span className="flex-1">
                    {text}
                    {statusLink && (
                        <>
                            {" "}
                            <Link
                                href={unavailableUrl(pathname)}
                                className="font-medium whitespace-nowrap underline underline-offset-4 hover:text-foreground"
                            >
                                See what&apos;s up →
                            </Link>
                        </>
                    )}
                </span>
                {action && (
                    <Button size="sm" variant="outline" onClick={onReconnect}>
                        {action}
                    </Button>
                )}
            </div>
        </div>
    );
}
