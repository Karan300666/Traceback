"use client";

import { useRef } from "react";

import { useMediaQuery } from "@/hooks/use-media-query";
import { gsap, useGSAP } from "@/lib/gsap";

export function CursorFollower() {
  const dot = useRef<HTMLDivElement>(null);
  const enabled = useMediaQuery("(pointer: fine) and (prefers-reduced-motion: no-preference)");

  useGSAP(
    () => {
      const element = dot.current;
      if (!enabled || !element) return;
      const xTo = gsap.quickTo(element, "x", { duration: 0.35, ease: "power3" });
      const yTo = gsap.quickTo(element, "y", { duration: 0.35, ease: "power3" });
      let shown = false;

      const onMove = (event: PointerEvent) => {
        if (!shown) {
          gsap.set(element, { x: event.clientX, y: event.clientY, autoAlpha: 1 });
          shown = true;
        }
        xTo(event.clientX);
        yTo(event.clientY);
      };
      const onOver = (event: PointerEvent) => {
        const interactive = (event.target as Element | null)?.closest("a, button");
        gsap.to(element, { scale: interactive ? 3 : 1, duration: 0.3, ease: "power3.out" });
      };

      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerover", onOver);
      return () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerover", onOver);
      };
    },
    { dependencies: [enabled] },
  );

  if (!enabled) return null;
  return (
    <div
      ref={dot}
      aria-hidden="true"
      className="pointer-events-none invisible fixed top-0 left-0 z-100 -mt-1.5 -ml-1.5 size-3 rounded-full bg-white mix-blend-difference"
    />
  );
}