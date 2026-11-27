import { MessageSquareOff } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";

export default function ConversationNotFound() {
    return (
        <div className="mx-auto flex max-w-md flex-1 flex-col items-center justify-center gap-4 p-6 text-center">
            <div className="rounded-full bg-muted p-3 text-muted-foreground">
                <MessageSquareOff className="size-6" />
            </div>
            <div className="space-y-1">
                <h2 className="text-lg font-semibold">Conversation not found</h2>
                <p className="text-sm text-muted-foreground">It may have been deleted, or the link is wrong.</p>
            </div>
            <Button render={<Link href="/chat" />} nativeButton={false}>
                Start a new chat
            </Button>
        </div>
    );
}
