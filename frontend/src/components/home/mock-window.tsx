import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export function MockWindow({ children, bodyClassName }: { children: ReactNode; bodyClassName?: string }) {
  return (
    <div className="overflow-hidden rounded-3xl border bg-card shadow-xl shadow-black/5 dark:shadow-black/40">
      <div className="flex items-center gap-2 border-b px-4 py-3" aria-hidden="true">
        <span className="size-2.5 rounded-full bg-border" />
        <span className="size-2.5 rounded-full bg-border" />
        <span className="size-2.5 rounded-full bg-border" />
        <span className="ml-3 text-xs text-muted-foreground">Traceback</span>
      </div>
      <div className={cn("relative", bodyClassName)}>{children}</div>
    </div>
  );
}