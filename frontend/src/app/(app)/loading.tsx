import { MessageSkeleton } from "@/components/chat/skelettons";

export default function Loading() {
    return (
        <div className="flex min-h-0 flex-1 flex-col">
            <div className="flex-1 overflow-y-auto">
                <div className="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-6">
                    <MessageSkeleton />
                    <MessageSkeleton />
                </div>
            </div>
        </div>
    );
}