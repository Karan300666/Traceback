"use client";

import { useRef, type KeyboardEvent, type PointerEvent } from "react";

import { useSidebar } from "@/components/ui/sidebar";
import {
  SIDEBAR_COLLAPSE_BELOW,
  SIDEBAR_KEYBOARD_STEP,
  SIDEBAR_WIDTH_DEFAULT,
  SIDEBAR_WIDTH_MAX,
  SIDEBAR_WIDTH_MIN,
  clampSidebarWidth,
  saveSidebarWidth,
} from "@/lib/sidebar-prefs";

/**
 * Drag handle on the right edge of the desktop chat-history panel (like Claude and ChatGPT).
 * Drag to resize, double-click to reset, arrow keys to adjust; dragging almost closed collapses
 * the panel. While dragging, the width is written straight to the CSS variable (no re-render per
 * pointer move); it is saved to a cookie on release so the server renders the same width.
 */
export function SidebarResizer({ initialWidth }: { initialWidth: number }) {
  const { state, isMobile, setOpen } = useSidebar();
  const handle = useRef<HTMLDivElement>(null);
  const drag = useRef<{ startX: number; startWidth: number; width: number } | null>(null);

  if (isMobile || state === "collapsed") return null;

  function currentWidth(): number {
    const container = handle.current?.closest<HTMLElement>('[data-slot="sidebar-container"]');
    return container ? container.getBoundingClientRect().width : initialWidth;
  }

  function apply(width: number): number {
    const clamped = clampSidebarWidth(width);
    handle.current
      ?.closest<HTMLElement>('[data-slot="sidebar-wrapper"]')
      ?.style.setProperty("--sidebar-width", `${clamped}px`);
    handle.current?.setAttribute("aria-valuenow", String(clamped));
    return clamped;
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    const width = currentWidth();
    drag.current = { startX: event.clientX, startWidth: width, width };
    document.documentElement.dataset.sidebarResizing = "";
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    if (!drag.current) return;
    drag.current.width = drag.current.startWidth + event.clientX - drag.current.startX;
    apply(drag.current.width);
  }

  function finish(collapseIfNarrow: boolean) {
    const current = drag.current;
    drag.current = null;
    delete document.documentElement.dataset.sidebarResizing;
    if (!current) return;
    if (collapseIfNarrow && current.width < SIDEBAR_COLLAPSE_BELOW) {
      apply(current.startWidth); // reopening restores the previous width
      setOpen(false);
      return;
    }
    saveSidebarWidth(apply(current.width));
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const targets: Record<string, number> = {
      ArrowLeft: currentWidth() - SIDEBAR_KEYBOARD_STEP,
      ArrowRight: currentWidth() + SIDEBAR_KEYBOARD_STEP,
      Home: SIDEBAR_WIDTH_MIN,
      End: SIDEBAR_WIDTH_MAX,
    };
    if (!(event.key in targets)) return;
    event.preventDefault();
    saveSidebarWidth(apply(targets[event.key]));
  }

  return (
    <div
      ref={handle}
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize chat history panel"
      aria-valuemin={SIDEBAR_WIDTH_MIN}
      aria-valuemax={SIDEBAR_WIDTH_MAX}
      aria-valuenow={initialWidth}
      tabIndex={0}
      title="Drag to resize · Double-click to reset"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={() => finish(true)}
      onPointerCancel={() => finish(false)}
      onDoubleClick={() => saveSidebarWidth(apply(SIDEBAR_WIDTH_DEFAULT))}
      onKeyDown={onKeyDown}
      className="group/resizer absolute inset-y-0 -right-1.5 z-20 hidden w-3 cursor-col-resize touch-none focus-visible:outline-none md:block"
    >
      <span
        aria-hidden="true"
        className="absolute inset-y-0 left-1/2 w-0.5 -translate-x-1/2 rounded-full bg-transparent transition-colors delay-75 group-hover/resizer:bg-brand/70 group-focus-visible/resizer:bg-brand group-active/resizer:bg-brand"
      />
    </div>
  );
}
