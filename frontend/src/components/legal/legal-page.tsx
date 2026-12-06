import Link from "next/link";
import type { ReactNode } from "react";

import { SiteFooter } from "@/components/home/site-footer";
import { Logo } from "@/components/brand/logo";
import { ModeToggle } from "@/components/mode-toggle";
import { Button } from "@/components/ui/button";
import { legalFact, type LegalFact } from "@/lib/legal";

export interface LegalSection {
  id: string;
  title: string;
  body: ReactNode;
}

interface LegalPageProps {
  title: string;
  version: string;
  /** ISO date, e.g. 2026-12-02. */
  updated: string;
  summaryTitle: string;
  summary: ReactNode;
  sections: LegalSection[];
}

/** Long-form text without a typography plugin: spacing and lists for plain HTML elements. */
const PROSE = [
  "max-w-[72ch] text-[0.975rem] leading-7 text-foreground/90",
  "[&_h2]:font-heading [&_h2]:text-2xl [&_h2]:font-semibold [&_h2]:tracking-tight [&_h2]:text-foreground",
  "[&_h3]:mt-8 [&_h3]:font-semibold [&_h3]:text-foreground",
  "[&_p]:mt-4 [&_ul]:mt-4 [&_ul]:list-disc [&_ul]:space-y-2 [&_ul]:pl-6 [&_ol]:mt-4 [&_ol]:list-decimal [&_ol]:space-y-2 [&_ol]:pl-6",
  "[&_a]:font-medium [&_a]:text-foreground [&_a]:underline [&_a]:decoration-brand [&_a]:underline-offset-4 [&_a:hover]:decoration-2",
  "[&_blockquote]:mt-4 [&_blockquote]:border-l-2 [&_blockquote]:border-brand [&_blockquote]:pl-4 [&_blockquote]:text-foreground",
  "[&_strong]:font-semibold [&_strong]:text-foreground [&_code]:rounded [&_code]:bg-muted [&_code]:px-1 [&_code]:text-[0.85em]",
].join(" ");

function formatDate(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${iso}T00:00:00Z`),
  );
}

export function LegalPage({ title, version, updated, summaryTitle, summary, sections }: LegalPageProps) {
  const toc = [{ id: "summary", title: summaryTitle }, ...sections];
  return (
    <div className="min-h-svh">
      <header className="fixed inset-x-0 top-0 z-50 border-b border-border/60 bg-background/80 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-2 px-6">
          <Link href="/" aria-label="Traceback home" className="mr-auto">
            <Logo />
          </Link>
          <ModeToggle />
          <Button render={<Link href="/login" />} nativeButton={false} variant="ghost" className="hidden sm:inline-flex">
            Log in
          </Button>
          <Button render={<Link href="/signup" />} nativeButton={false} className="rounded-full px-5">
            Get started
          </Button>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-6 pt-28 pb-24 sm:pt-32">
        <header className="max-w-3xl">
          <p className="text-sm font-medium text-brand">Legal</p>
          <h1 className="mt-2 font-heading text-4xl font-semibold tracking-tight sm:text-5xl">{title}</h1>
          <p className="mt-4 text-sm text-muted-foreground">
            Version {version} <span aria-hidden="true">·</span> Last updated{" "}
            <time dateTime={updated}>{formatDate(updated)}</time>
          </p>
        </header>

        <div className="mt-12 grid gap-12 lg:grid-cols-[15rem_minmax(0,1fr)]">
          <nav aria-label="On this page" className="lg:sticky lg:top-24 lg:max-h-[calc(100svh-7rem)] lg:self-start lg:overflow-y-auto">
            <p className="text-sm font-medium">On this page</p>
            <ol className="mt-3 space-y-2 border-l text-sm">
              {toc.map((item) => (
                <li key={item.id}>
                  <a
                    href={`#${item.id}`}
                    className="-ml-px block border-l border-transparent pl-4 text-muted-foreground transition-colors hover:border-foreground hover:text-foreground"
                  >
                    {item.title}
                  </a>
                </li>
              ))}
            </ol>
          </nav>

          <article className={PROSE}>
            <section
              id="summary"
              aria-labelledby="summary-title"
              className="scroll-mt-24 rounded-2xl border bg-card/60 p-6 sm:p-8"
            >
              <h2 id="summary-title">{summaryTitle}</h2>
              {summary}
            </section>
            {sections.map((section) => (
              <section key={section.id} id={section.id} aria-labelledby={`${section.id}-title`} className="mt-14 scroll-mt-24">
                <h2 id={`${section.id}-title`}>
                  <a href={`#${section.id}`} className="!font-semibold !no-underline">
                    {section.title}
                  </a>
                </h2>
                {section.body}
              </section>
            ))}
          </article>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}

/** A fact from LEGAL_FACTS, or a visible marker when it has not been configured. */
export function Fact({ name, email = false }: { name: LegalFact; email?: boolean }) {
  const value = legalFact(name);
  if (!value) {
    return (
      <mark className="rounded bg-amber-200/70 px-1 font-mono text-[0.85em] text-foreground dark:bg-amber-400/25">
        [{name} not set]
      </mark>
    );
  }
  return email ? <a href={`mailto:${value}`}>{value}</a> : <>{value}</>;
}

/** An external link that opens in a new tab. */
export function Ext({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}
