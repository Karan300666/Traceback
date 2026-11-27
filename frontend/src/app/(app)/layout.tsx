import { redirect } from "next/navigation";
import { Suspense, type ReactNode } from "react";

import { AppHeader } from "@/components/app-header";
import { AppSidebar } from "@/components/app-sidebar";
import { MessageSkeleton } from "@/components/chat/skelettons";
import { ConversationsProvider } from "@/components/conversations/conversations-provider";
import { CommandPaletteProvider } from "@/components/layout/command-palette";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchConversationPage } from "@/lib/server/conversations";
import { getSession } from "@/lib/server/session";
import { getCurrentUser } from "@/lib/server/user";

/**
 * With Cache Components, reading the session outside <Suspense> is a build error, so the
 * static shell is a skeleton and everything that needs the session streams in behind it.
 */
export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<AppShellFallback />}>
      <AuthenticatedApp>{children}</AuthenticatedApp>
    </Suspense>
  );
}

async function AuthenticatedApp({ children }: { children: ReactNode }) {
  // Second check after the proxy: never trust the proxy alone.
  const session = await getSession();
  if (!session) redirect("/login");

  const [current, conversations] = await Promise.all([
    getCurrentUser(),
    fetchConversationPage(session, null),
  ]);
  if (current.status === "unauthorized" || conversations.status === "unauthorized") redirect("/session-ended");
  const user = current.status === "ok" ? current.user : null;

  return (
    <ConversationsProvider initialPage={conversations.status === "ok" ? conversations.data : null}>
      <CommandPaletteProvider>
        <SidebarProvider>
          <AppSidebar user={{ name: user?.name ?? "Your account", email: user?.email ?? "" }} />
          <SidebarInset className="h-svh overflow-hidden">
            <AppHeader />
            {children}
          </SidebarInset>
        </SidebarProvider>
      </CommandPaletteProvider>
    </ConversationsProvider>
  );
}

function AppShellFallback() {
  return (
    <div className="flex h-svh" aria-busy="true">
      <div className="hidden w-64 shrink-0 flex-col gap-3 border-r bg-sidebar p-3 md:flex">
        <Skeleton className="h-7 w-28" />
        <Skeleton className="h-8 w-full" />
        <div className="mt-4 space-y-2">
          {Array.from({ length: 6 }, (_, index) => (
            <Skeleton key={index} className="h-7 w-full" />
          ))}
        </div>
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="h-14 shrink-0 border-b" />
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-6">
          <MessageSkeleton />
          <MessageSkeleton />
        </div>
      </div>
    </div>
  );
}
