import { cn } from "@/lib/utils";

import styles from "./bounce-loader.module.css";

/**
 * Loading state: a bouncing, shape-shifting ball and "Please wait, loading..." whose dots come
 * and go. CSS only (a Server Component, no JavaScript), hidden for the first 300 ms, a still
 * version for prefers-reduced-motion. Screen readers hear only "Loading".
 */

export function BounceLoader({ fullPage = false }: { fullPage?: boolean }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-center justify-center px-4 py-8",
        fullPage ? "min-h-svh bg-background" : "min-h-0 flex-1",
      )}
    >
      <span className="sr-only">Loading</span>
      <div aria-hidden="true" className={cn(styles.root, "flex flex-col items-center gap-5")}>
        <div className={styles.stage}>
          <div className={styles.shadow} />
          <div className={styles.ball}>
            <div className={styles.shape} />
          </div>
        </div>
        <p className="font-heading text-sm text-muted-foreground sm:text-base">
          Please wait, loading
          <span className={styles.dots}>
            <span>.</span>
            <span>.</span>
            <span>.</span>
          </span>
        </p>
      </div>
    </div>
  );
}
