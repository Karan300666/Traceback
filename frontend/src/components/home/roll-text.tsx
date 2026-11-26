import { cn } from "@/lib/utils";

const EASE = "transition-transform duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none";

export function RollText({ children, className }: { children: string; className?: string }) {
  return (
    <span className={cn("relative inline-flex overflow-hidden", className)}>
      <span className={cn(EASE, "group-hover:-translate-y-full")}>{children}</span>
      <span aria-hidden="true" className={cn(EASE, "absolute inset-0 translate-y-full group-hover:translate-y-0")}>
        {children}
      </span>
    </span>
  );
}