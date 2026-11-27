"use client";

import { createContext, useContext, useEffect, useState, useSyncExternalStore, type ReactNode } from "react";

import { getWsTicket } from "@/lib/actions/conversations";
import { ChatSocket, type SocketStatus } from "@/lib/chat/chat-socket";
import { goToSessionEnded } from "@/lib/session-ended";

const ChatSocketContext = createContext<ChatSocket | null>(null);

/**
 * One WebSocket for the whole chat area. It lives in app/(app)/chat/layout.tsx, so moving
 * between /chat and /chat/[conversationId] keeps the same connection.
 */
export function ChatSocketProvider({ children }: { children: ReactNode }) {
  const [socket] = useState(
    () =>
      new ChatSocket({
        url: process.env.NEXT_PUBLIC_WS_URL,
        getTicket: getWsTicket,
        onUnauthorized: goToSessionEnded,
      }),
  );

  useEffect(() => {
    socket.start();
    return () => socket.stop();
  }, [socket]);

  return <ChatSocketContext.Provider value={socket}>{children}</ChatSocketContext.Provider>;
}

const serverStatus = (): SocketStatus => "stopped";

export function useChatSocket() {
  const socket = useContext(ChatSocketContext);
  if (!socket) throw new Error("useChatSocket must be used inside ChatSocketProvider");
  const status = useSyncExternalStore(socket.subscribe, socket.getStatus, serverStatus);
  return { status, ask: socket.ask, reconnect: socket.reconnect, configured: Boolean(process.env.NEXT_PUBLIC_WS_URL) };
}
