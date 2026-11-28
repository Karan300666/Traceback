"use client";

import { PanelLeftIcon } from "lucide-react";
import { usePathname } from "next/navigation";

import { CommandPaletteTrigger } from "@/components/layout/command-palette";
import { useSidebarPeek } from "@/components/layout/sidebar-peek";
import { ModeToggle } from "@/components/mode-toggle";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { useSidebar } from "@/components/ui/sidebar";
import { cn } from "@/lib/utils";

/** Phones: opens the slide-over chat-history panel. */
function OpenPanelButton({ className }: { className?: string }) {
  const { toggleSidebar } = useSidebar();

  return (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label="Open sidebar"
      title="Open sidebar (Ctrl+B)"
      className={className}
      onClick={toggleSidebar}
    >
      <PanelLeftIcon />
    </Button>
  );
}

export function AppHeader() {
  const pathname = usePathname();
  const { state } = useSidebar();
  const { peeking } = useSidebarPeek();
  const title = pathname.startsWith("/settings") ? "Settings" : "Chat";

  return (
    <header
      className={cn(
        "flex h-14 shrink-0 items-center gap-2 border-b bg-background/80 px-4 backdrop-blur",
        // Desktop with the panel collapsed: the fixed panel button sits in the top-left corner.
        state === "collapsed" && "md:pl-14",
      )}
    >
      {/* Phones only: desktop uses the single fixed PanelToggle. */}
      <OpenPanelButton className="md:hidden" />
      <Separator orientation="vertical" className="mr-2 data-[orientation=vertical]:h-4 md:hidden" />
      {/* Desktop: no title while the panel is open or peeking over the page (the panel would
          slide over it). It fades so the panel's slide-in stays clean. */}
      <span
        className={cn(
          "text-sm font-medium transition-opacity duration-150",
          state === "expanded" && "md:hidden",
          peeking && "md:opacity-0",
        )}
      >
        {title}
      </span>
      <div className="ml-auto flex items-center gap-2">
        <CommandPaletteTrigger />
        <ModeToggle />
      </div>
    </header>
  );
}
