import type { Source } from "@/lib/types";
import { cn } from "@/lib/utils";

const POINTS: Record<Source, [number, number]> = {
    gmail: [100, 38],
    notion: [46, 138],
    jira: [154, 138],
};

export function NetworkFallback({ active = [], className }: { active?: Source[]; className?: string }) {
    const sources = Object.keys(POINTS) as Source[];
    return (
        <svg viewBox="0 0 200 200" className={cn("size-full", className)} aria-hidden="true" preserveAspectRatio="xMidYMid meet">
            {sources.map((source) => (
                <line
                    key={source}
                    x1="100"
                    y1="100"
                    x2={POINTS[source][0]}
                    y2={POINTS[source][1]}
                    strokeWidth="1.5"
                    className={cn("stroke-border", active.includes(source) && "stroke-primary")}
                />
            ))}
            {sources.map((source) => (
                <circle
                    key={`${source}-node`}
                    cx={POINTS[source][0]}
                    cy={POINTS[source][1]}
                    r="9"
                    className={active.includes(source) ? "fill-primary" : "fill-muted-foreground/60"}
                />
            ))}
            <circle cx="100" cy="100" r="14" className="fill-primary" />
        </svg>
    );
}