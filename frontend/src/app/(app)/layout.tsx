import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Suspense, type CSSProperties, type ReactNode } from "react";

import { AppHeader } from "@/components/app-header";
import { AppSidebar } from "@/components/app-sidebar";
import { BounceLoader } from "@/components/feedback/bounce-loader";
import { ConversationsProvider } from "@/components/conversations/conversations-provider";
import { CommandPaletteProvider } from "@/components/layout/command-palette";
import { PanelToggle } from "@/components/layout/panel-toggle";
import { SidebarPeekProvider } from "@/components/layout/sidebar-peek";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { fetchConversationPage } from "@/lib/server/conversations";
import { getSession } from "@/lib/server/session";
import { SIDEBAR_STATE_COOKIE, SIDEBAR_WIDTH_COOKIE, parseSidebarWidth } from "@/lib/sidebar-prefs";
import { redirectToUnavailable } from "@/lib/server/unavailable";
import { getCurrentUser } from "@/lib/server/user";

/**
 * With Cache Components, reading the session outside <Suspense> is a build error, so the
 * static shell is the loading screen and everything that needs the session streams in behind it.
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

  const [current, conversations, jar] = await Promise.all([
    getCurrentUser(),
    fetchConversationPage(session, null),
    cookies(),
  ]);
  if (current.status === "unauthorized" || conversations.status === "unauthorized") redirect("/session-ended");
  if ((current.status === "unavailable" && current.down) || (conversations.status === "unavailable" && conversations.down)) {
    await redirectToUnavailable();
  }
  const user = current.status === "ok" ? current.user : null;
  // The panel's width and open/collapsed state are remembered in cookies and applied here, so a
  // reload renders them straight away (no jump).
  const sidebarWidth = parseSidebarWidth(jar.get(SIDEBAR_WIDTH_COOKIE)?.value);
  const sidebarOpen = jar.get(SIDEBAR_STATE_COOKIE)?.value !== "false";

  return (
    <ConversationsProvider initialPage={conversations.status === "ok" ? conversations.data : null}>
      <CommandPaletteProvider>
        <SidebarProvider
          defaultOpen={sidebarOpen}
          style={{ "--sidebar-width": `${sidebarWidth}px` } as CSSProperties}
        >
          <SidebarPeekProvider>
            <PanelToggle />
            <AppSidebar
              user={{ name: user?.name ?? "Your account", email: user?.email ?? "" }}
              width={sidebarWidth}
            />
            <SidebarInset className="h-svh overflow-hidden">
              <AppHeader />
              {children}
            </SidebarInset>
          </SidebarPeekProvider>
        </SidebarProvider>
      </CommandPaletteProvider>
    </ConversationsProvider>
  );
}

function AppShellFallback() {
  return <BounceLoader fullPage />;
}
