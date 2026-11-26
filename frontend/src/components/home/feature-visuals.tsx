import { Check, KeyRound, Lock, ShieldCheck, Trash2 } from "lucide-react";
import type { ReactNode } from "react";

import { SourceGlyph } from "@/components/home/story-panels";
import { Badge } from "@/components/ui/badge";
import type { FeatureVisualKind } from "@/lib/home-content";

const CHIP = "rounded border px-1.5 text-[0.7rem] leading-5 font-medium text-muted-foreground";

function Row({ children }: { children: ReactNode }) {
  return (
    <div data-stack-item className="flex items-center gap-3 rounded-xl border bg-background/60 px-4 py-3 text-sm">
      {children}
    </div>
  );
}

export function FeatureVisual({ kind }: { kind: FeatureVisualKind }) {
  switch (kind) {
    case "citations":
      return (
        <>
          <Row>
            <span className="flex-1">The launch moved to March 14.</span>
            <span className={CHIP}>GMAIL-1</span>
            <Check className="size-4 text-brand" />
          </Row>
          <Row>
            <span className="flex-1">PX-142 is blocked on the rate limit.</span>
            <span className={CHIP}>JIRA-1</span>
            <Check className="size-4 text-brand" />
          </Row>
          <Row>
            <span className="flex-1 underline decoration-amber-500 decoration-dotted underline-offset-4">
              The budget is approved.
            </span>
            <span className="text-xs font-medium text-amber-600 dark:text-amber-400">Unverified</span>
          </Row>
        </>
      );
    case "sources":
      return (
        <>
          {(["gmail", "notion", "jira"] as const).map((source) => (
            <Row key={source}>
              <SourceGlyph source={source} />
              <span className="flex-1 font-medium capitalize">{source}</span>
              <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
                <span className="size-1.5 animate-pulse rounded-full bg-brand" />
                Live
              </span>
            </Row>
          ))}
        </>
      );
    case "memory":
      return (
        <>
          {[
            { type: "role", text: "You are the PM on Project X" },
            { type: "preference", text: "Keep answers short" },
            { type: "alias", text: "Phoenix is Project X" },
          ].map((memory) => (
            <Row key={memory.text}>
              <Badge variant="secondary">{memory.type}</Badge>
              <span className="flex-1">{memory.text}</span>
              <Trash2 className="size-4 text-muted-foreground" />
            </Row>
          ))}
        </>
      );
    case "security":
      return (
        <>
          <Row>
            <Lock className="size-4 text-brand" />
            <span>Read-only access to each app</span>
          </Row>
          <Row>
            <KeyRound className="size-4 text-brand" />
            <span>Tokens encrypted at rest</span>
          </Row>
          <Row>
            <ShieldCheck className="size-4 text-brand" />
            <span>Your data stays in your apps</span>
          </Row>
        </>
      );
  }
}