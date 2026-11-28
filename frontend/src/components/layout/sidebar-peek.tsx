"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent,
  type ReactNode,
} from "react";

import { useSidebar } from "@/components/ui/sidebar";

/**
 * "Peek" for the collapsed desktop chat-history panel (like Claude): hovering the open button
 * slides the panel in over the page; leaving both the button and the panel slides it away;
 * clicking pins it open. Mouse and pen only: touch keeps plain tap-to-open.
 */

const SHOW_DELAY_MS = 120; // passing over the button quickly does not flash the panel
const HIDE_DELAY_MS = 280; // time to cross the gap between button and panel

interface PeekValue {
  /** The collapsed panel is currently shown over the page. */
  peeking: boolean;
  /** Pointer entered the open button or the panel. */
  enter: (event: PointerEvent) => void;
  /** Pointer left the open button or the panel. */
  leave: (event: PointerEvent) => void;
  /** Stop peeking now (e.g. the panel was pinned open). */
  dismiss: () => void;
}

const PeekContext = createContext<PeekValue | null>(null);

export function useSidebarPeek(): PeekValue {
  const value = useContext(PeekContext);
  if (!value) throw new Error("useSidebarPeek must be used inside SidebarPeekProvider");
  return value;
}

const isHoverPointer = (event: PointerEvent) => event.pointerType === "mouse" || event.pointerType === "pen";

/** A menu opened from inside the panel renders outside it; keep the panel while one is open. */
const menuOpenInPanel = () =>
  document.querySelector('[data-slot="sidebar-container"] [data-popup-open]') !== null;

export function SidebarPeekProvider({ children }: { children: ReactNode }) {
  const { state, isMobile } = useSidebar();
  const [peek, setPeek] = useState(false);
  const timer = useRef<number | null>(null);

  const clearTimer = useCallback(() => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
  }, []);

  const scheduleHide = useCallback(() => {
    clearTimer();
    const check = () => {
      if (menuOpenInPanel()) {
        timer.current = window.setTimeout(check, HIDE_DELAY_MS);
        return;
      }
      timer.current = null;
      setPeek(false);
    };
    timer.current = window.setTimeout(check, HIDE_DELAY_MS);
  }, [clearTimer]);

  const enter = useCallback(
    (event: PointerEvent) => {
      if (!isHoverPointer(event)) return;
      clearTimer();
      timer.current = window.setTimeout(() => {
        timer.current = null;
        setPeek(true);
      }, SHOW_DELAY_MS);
    },
    [clearTimer],
  );

  const leave = useCallback(
    (event: PointerEvent) => {
      if (isHoverPointer(event)) scheduleHide();
    },
    [scheduleHide],
  );

  const dismiss = useCallback(() => {
    clearTimer();
    setPeek(false);
  }, [clearTimer]);

  useEffect(() => clearTimer, [clearTimer]);

  // Only a collapsed desktop panel can peek; once pinned open, the flag no longer applies.
  const peeking = peek && state === "collapsed" && !isMobile;
  const value = useMemo(() => ({ peeking, enter, leave, dismiss }), [peeking, enter, leave, dismiss]);

  return <PeekContext.Provider value={value}>{children}</PeekContext.Provider>;
}
