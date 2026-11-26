import { SidebarMenuItem, SidebarMenuSkeleton } from "@/components/ui/sidebar";
import { Skeleton } from "@/components/ui/skeleton";

export function MessageSkeleton() {
    return (
        <div className="space-y-3" aria-hidden="true">
            <Skeleton className="ml-auto h-9 w-2/5 rounded-2xl" />
            <Skeleton className="h-10 w-full rounded-xl" />
            <div className="space-y-2">
                <Skeleton className="h-4 w-full" />
                <Skeleton className="h-4 w-11/12" />
                <Skeleton className="h-4 w-3/4" />
            </div>
        </div>
    );
}

export function ConversationListSkeleton({ rows = 5 }: { rows?: number }) {
    return (
        <>
            {Array.from({ length: rows }, (_, index) => (
                <SidebarMenuItem key={index}>
                    <SidebarMenuSkeleton showIcon />
                </SidebarMenuItem>
            ))}
        </>
    );
}