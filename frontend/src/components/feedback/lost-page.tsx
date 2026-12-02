import Link from "next/link";
import type { CSSProperties } from "react";

import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import styles from "./lost-page.module.css";

/**
 * 404 page: a giant "404" with a lost sock floating in the zero, a scrolling banner and a joke.
 * A Server Component with CSS animations only (the root not-found is sent with every page).
 */

interface Action {
  label: string;
  href: string;
}

interface LostPageProps {
  /** Read by screen readers as the page heading, e.g. "Page not found". */
  title: string;
  /** Short phrases for the scrolling banner (decorative). */
  banner: string[];
  headline: string;
  joke: string;
  primary: Action;
  secondary?: Action;
  /** Outside the app layout: fill the screen. */
  fullPage?: boolean;
}

type Vars = CSSProperties & Record<`--${string}`, number>;

function Sock({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 84" className={className} aria-hidden="true">
      <path
        d="M19 4h27v42c0 13-6 22-19 27l-11 4c-8 3-14-2-13-9 1-6 6-9 12-12l4-2z"
        className="fill-brand"
      />
      <rect x="19" y="4" width="27" height="14" rx="2" className="fill-foreground" />
      <path d="M19 11h27" className="stroke-brand" strokeWidth="3" />
      <circle cx="13" cy="66" r="2.4" className="fill-background/60" />
      <circle cx="33" cy="38" r="2" className="fill-background/60" />
      <circle cx="26" cy="54" r="1.6" className="fill-background/60" />
    </svg>
  );
}

export function LostPage({ title, banner, headline, joke, primary, secondary, fullPage = false }: LostPageProps) {
  const Root = fullPage ? "main" : "div";
  const items = [...banner, ...banner]; // twice, so the scroll loops without a gap

  return (
    <Root
      className={cn(
        styles.root,
        "flex flex-col items-center justify-center gap-10 py-14 text-center",
        fullPage ? "min-h-svh" : "min-h-0 flex-1 overflow-y-auto",
      )}
    >
      <h1>
        <span className="sr-only">{title}</span>
        <span aria-hidden="true" className={styles.digits}>
          <span className={styles.digit} style={{ "--d": 0 } as Vars}>
            <span>4</span>
          </span>
          <span className={cn(styles.digit, styles.zero)} style={{ "--d": 1 } as Vars}>
            <span>0</span>
            <Sock className={styles.sock} />
          </span>
          <span className={styles.digit} style={{ "--d": 2 } as Vars}>
            <span>4</span>
          </span>
        </span>
      </h1>

      <div aria-hidden="true" className={cn(styles.band, "py-2.5 font-heading text-sm font-semibold tracking-widest uppercase sm:text-base")}>
        <div className={styles.track}>
          {items.map((item, i) => (
            <span key={i} className="flex items-center gap-6 pr-6">
              {item}
              <span>✦</span>
            </span>
          ))}
        </div>
      </div>

      <div className="flex max-w-2xl flex-col items-center gap-4 px-4">
        <p className={cn(styles.later, "font-heading text-2xl font-semibold tracking-tight text-balance sm:text-4xl")} style={{ "--n": 0 } as Vars}>
          {headline}
        </p>
        <p className={cn(styles.later, "max-w-lg text-muted-foreground text-pretty")} style={{ "--n": 1 } as Vars}>
          {joke}
        </p>
        <div className={cn(styles.later, "mt-2 flex flex-wrap justify-center gap-3")} style={{ "--n": 2 } as Vars}>
          <Link href={primary.href} className={cn(buttonVariants({ size: "lg" }), "px-5")}>
            {primary.label}
          </Link>
          {secondary && (
            <Link href={secondary.href} className={cn(buttonVariants({ variant: "outline", size: "lg" }), "px-5")}>
              {secondary.label}
            </Link>
          )}
        </div>
      </div>
    </Root>
  );
}
