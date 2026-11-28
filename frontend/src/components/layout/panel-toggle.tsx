"use client";

import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import type { PointerEvent } from "react";

import { useSidebarPeek } from "@/components/layout/sidebar-peek";
import { useSidebar } from "@/components/ui/sidebar";

/**
 * The one desktop button for the chat-history panel (like ChatGPT). It stays fixed in the top-left
 * corner above everything, so it never moves or doubles up while the panel slides in and out:
 * - panel collapsed: hover peeks the panel, click pins it open;
 * - panel open: click collapses it.
 * The panel header and the top bar leave room for it. Phones use the top-bar button instead.
 */
export function PanelToggle() {
  const { state, setOpen } = useSidebar();
  const { peeking, enter, leave, dismiss } = useSidebarPeek();
  const open = state === "expanded";
  const label = open ? "Close sidebar" : peeking ? "Keep sidebar open" : "Open sidebar";

  return (
    <button
      type="button"
      aria-label={label}
      aria-expanded={open}
      title={`${label} (Ctrl+B)`}
      onPointerEnter={(event: PointerEvent) => {
        if (!open) enter(event); // only a collapsed panel peeks
      }}
      onPointerLeave={leave}
      onClick={() => {
        dismiss();
        setOpen(!open);
      }}
      className="fixed top-3 left-3 z-50 hidden size-8 items-center justify-center rounded-md text-foreground/70 transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none md:inline-flex"
    >
      {open ? <PanelLeftClose className="size-4" /> : <PanelLeftOpen className="size-4" />}
    </button>
  );
}
