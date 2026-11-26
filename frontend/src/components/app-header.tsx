"use client";

import { usePathname } from "next/navigation";

import { CommandPaletteTrigger } from "@/components/layout/command-palette";
import { ModeToggle } from "@/components/mode-toggle";
import { Separator } from "@/components/ui/separator";
import { SidebarTrigger } from "@/components/ui/sidebar";

export function AppHeader() {
  const pathname = usePathname();
  const title = pathname.startsWith("/settings") ? "Settings" : "Chat";

  return (
    <header className="flex h-14 shrink-0 items-center gap-2 border-b bg-background/80 px-4 backdrop-blur">
      <SidebarTrigger />
      <Separator orientation="vertical" className="mr-2 data-[orientation=vertical]:h-4" />
      <span className="text-sm font-medium">{title}</span>
      <div className="ml-auto flex items-center gap-2">
        <CommandPaletteTrigger />
        <ModeToggle />
      </div>
    </header>
  );
}