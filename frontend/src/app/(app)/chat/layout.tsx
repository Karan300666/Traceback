import type { ReactNode } from "react";

import { ChatSocketProvider } from "@/components/chat/chat-socket-provider";

/** Shared by /chat and /chat/[conversationId], so switching between them keeps one socket. */
export default function ChatLayout({ children }: { children: ReactNode }) {
  return <ChatSocketProvider>{children}</ChatSocketProvider>;
}
