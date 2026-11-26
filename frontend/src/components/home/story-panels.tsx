import { ArrowUp, FileText, ListChecks, Mail, Route, ShieldCheck, type LucideIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  STORY_ANSWER,
  STORY_PLAN,
  STORY_PLAN_REASONING,
  STORY_QUESTION,
  STORY_RESULTS,
} from "@/lib/home-content";
import { SOURCE_LABELS } from "@/lib/labels";
import type { Source } from "@/lib/types";
import { cn } from "@/lib/utils";

const SOURCE_ICON: Record<Source, LucideIcon> = { gmail: Mail, notion: FileText, jira: ListChecks };
const CHIP = "mx-0.5 inline-flex rounded border px-1 align-middle text-[0.7rem] leading-5 font-medium";

export function SourceGlyph({ source, className }: { source: Source; className?: string }) {
  const Icon = SOURCE_ICON[source];
  return (
    <span className={cn("grid size-8 shrink-0 place-items-center rounded-lg border bg-background", className)}>
      <Icon className="size-4" />
    </span>
  );
}

export function QuestionPanel() {
  return (
    <div className="flex h-full min-h-56 flex-col justify-end gap-4">
      <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-3 text-primary-foreground">
        <span data-question>{STORY_QUESTION}</span>
      </div>
      <div className="flex items-center gap-2 rounded-xl border bg-background/60 px-3 py-2.5 text-sm text-muted-foreground">
        <span className="flex-1">Ask about your projects</span>
        <span className="grid size-7 place-items-center rounded-lg bg-primary text-primary-foreground">
          <ArrowUp className="size-4" />
        </span>
      </div>
    </div>
  );
}

export function PlanPanel() {
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Route className="size-4" />
        Plan
        <Badge variant="secondary">Searched your sources</Badge>
      </div>
      <p className="text-sm text-muted-foreground">{STORY_PLAN_REASONING}</p>
      <ul className="space-y-2">
        {STORY_PLAN.map((step) => (
          <li key={step.source} data-plan-row className="flex items-center gap-3 rounded-xl border bg-background/60 p-3">
            <SourceGlyph source={step.source} />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{SOURCE_LABELS[step.source]}</p>
              <p className="truncate text-xs text-muted-foreground">{step.keywords}</p>
            </div>
            <span className="text-xs text-muted-foreground">{step.range}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function SearchPanel() {
  return (
    <div className="relative">
      <div className="mb-4 flex items-center justify-between text-sm text-muted-foreground">
        <span>Ranking 14 results</span>
        <span className="font-medium text-foreground">3 relevant</span>
      </div>
      <div className="grid gap-3">
        {STORY_RESULTS.map((result) => (
          <div key={result.id} data-search-card className="flex items-center gap-3 rounded-xl border bg-card p-3 shadow-sm">
            <SourceGlyph source={result.source} />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">{result.title}</p>
              <p className="text-xs text-muted-foreground">{result.meta}</p>
            </div>
            <span className={cn(CHIP, "text-muted-foreground")}>{result.id}</span>
          </div>
        ))}
      </div>
      <div data-scan aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 h-px bg-brand opacity-0" />
    </div>
  );
}

export function AnswerPanel() {
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <ShieldCheck className="size-4 text-brand" />
        Checked against sources
      </div>
      <p className="space-y-2 leading-7">
        {STORY_ANSWER.map((sentence) => (
          <span key={sentence.text} data-answer-sentence className="block">
            {sentence.flagged ? (
              <>
                <span
                  data-flag-line
                  className="bg-size-[100%_2px] bg-bottom bg-no-repeat pb-0.5 [box-decoration-break:clone]"
                  style={{ backgroundImage: "linear-gradient(var(--color-amber-500), var(--color-amber-500))" }}
                >
                  {sentence.text}
                </span>
                <span data-flag-tag className={cn(CHIP, "ml-2 border-amber-500/40 text-amber-600 dark:text-amber-400")}>
                  Unverified
                </span>
              </>
            ) : (
              <>
                {sentence.text}
                <span data-cite className={cn(CHIP, "text-muted-foreground")}>
                  {sentence.cite}
                </span>
              </>
            )}
          </span>
        ))}
      </p>
    </div>
  );
}

export const STORY_PANELS = [QuestionPanel, PlanPanel, SearchPanel, AnswerPanel] as const;