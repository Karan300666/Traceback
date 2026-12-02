import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";

import { ChatScreen } from "@/components/chat/chat-screen";
import { isUuid } from "@/lib/chat/convert";
import { fetchConversationHistory } from "@/lib/server/conversations";
import { getSession } from "@/lib/server/session";
import { redirectToUnavailable } from "@/lib/server/unavailable";

export const metadata: Metadata = { title: "Chat" };

export default async function ConversationPage({ params }: { params: Promise<{ conversationId: string }> }) {
    const { conversationId } = await params;
    if (!isUuid(conversationId)) notFound();

    const session = await getSession();
    if (!session) redirect("/login");

    const history = await fetchConversationHistory(session, conversationId);
    if (history.status === "not_found") notFound(); // also another user's conversation
    if (history.status === "unauthorized") redirect("/session-ended");
    if (history.status === "unavailable" && history.down) await redirectToUnavailable();
    if (history.status === "unavailable") throw new Error("The conversation could not be loaded.");

    return (
        <ChatScreen
            key={conversationId}
            conversationId={conversationId}
            initialMessages={history.data.messages}
            truncated={history.data.truncated}
        />
    );
}
