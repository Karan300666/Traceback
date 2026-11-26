import { ChatComposer } from "@/components/chat/chat-composer";
import { ChatEmptyState } from "@/components/chat/empty-state";
import { MessageView } from "@/components/chat/message-view";
import { PipelineStatus } from "@/components/chat/pipeline-status";
import { MessageSkeleton } from "@/components/chat/skelettons";
import { FadeIn } from "@/components/motion/fade-in";
import { mockMessages } from "@/lib/mock-data";

export default async function ChatPage({ searchParams }: { searchParams: Promise<{ view?: string }> }) {
    const { view } = await searchParams;
    const messages = view === "empty" || view === "loading" ? [] : mockMessages;

    return (
        <div className="flex min-h-0 flex-1 flex-col">
            <div className="flex-1 overflow-y-auto">
                {view === "empty" ? (
                    <ChatEmptyState />
                ) : (
                    <div className="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-6">
                        {view === "loading" && (
                            <>
                                <MessageSkeleton />
                                <MessageSkeleton />
                            </>
                        )}
                        {messages.map((message) => (
                            <FadeIn key={message.id}>
                                <MessageView message={message} />
                            </FadeIn>
                        ))}
                        {view === "thinking" && <PipelineStatus phase="searching" sources={["gmail", "notion"]} />}
                    </div>
                )}
            </div>
            <ChatComposer />
        </div>
    );
}