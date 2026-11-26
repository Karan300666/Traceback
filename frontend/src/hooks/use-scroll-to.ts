import { useLenis } from "lenis/react";
import { useCallback } from "react";

export function useScrollTo() {
  const lenis = useLenis();
  return useCallback(
    (selector: string) => {
      if (lenis) {
        lenis.scrollTo(selector, { duration: 1.4 });
        return;
      }
      document.querySelector(selector)?.scrollIntoView({ block: "start" });
    },
    [lenis],
  );
}