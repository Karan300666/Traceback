import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { AppHeader } from "@/components/app-header";
import { AppSidebar } from "@/components/app-sidebar";
import { CommandPaletteProvider } from "@/components/layout/command-palette";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { getSession } from "@/lib/server/session";
import { getCurrentUser } from "@/lib/server/user";

export default async function AppLayout({ children }: { children: ReactNode }) {
  // Second check after the proxy: never trust the proxy alone.
  const session = await getSession();
  if (!session) redirect("/login");

  const current = await getCurrentUser();
  if (current.status === "unauthorized") redirect("/session-ended");
  const user = current.status === "ok" ? current.user : null;

  return (
    <CommandPaletteProvider>
      <SidebarProvider>
        <AppSidebar user={{ name: user?.name ?? "Your account", email: user?.email ?? "" }} />
        <SidebarInset className="h-svh overflow-hidden">
          <AppHeader />
          {children}
        </SidebarInset>
      </SidebarProvider>
    </CommandPaletteProvider>
  );
}