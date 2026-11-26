"use client";

import { useRef, type ReactNode } from "react";

import { useMediaQuery } from "@/hooks/use-media-query";
import { gsap, useGSAP } from "@/lib/gsap";

const FINE_POINTER = "(pointer: fine) and (prefers-reduced-motion: no-preference)";

export function Magnetic({ children, strength = 0.3 }: { children: ReactNode; strength?: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const enabled = useMediaQuery(FINE_POINTER);

  useGSAP(
    () => {
      const element = ref.current;
      if (!element || !enabled) return;
      const xTo = gsap.quickTo(element, "x", { duration: 0.7, ease: "elastic.out(1, 0.4)" });
      const yTo = gsap.quickTo(element, "y", { duration: 0.7, ease: "elastic.out(1, 0.4)" });

      const onMove = (event: PointerEvent) => {
        const rect = element.getBoundingClientRect();
        xTo((event.clientX - (rect.left + rect.width / 2)) * strength);
        yTo((event.clientY - (rect.top + rect.height / 2)) * strength);
      };
      const onLeave = () => {
        xTo(0);
        yTo(0);
      };

      element.addEventListener("pointermove", onMove);
      element.addEventListener("pointerleave", onLeave);
      return () => {
        element.removeEventListener("pointermove", onMove);
        element.removeEventListener("pointerleave", onLeave);
      };
    },
    { dependencies: [enabled, strength] },
  );

  return (
    <span ref={ref} className="inline-block">
      {children}
    </span>
  );
}