import { FadeIn } from "@/components/motion/fade-in";
import { TiltCard } from "@/components/motion/tilt-card";
import { Badge } from "@/components/ui/badge";
import { SOURCE_LABELS } from "@/lib/labels";
import { safeHttpUrl } from "@/lib/safe-url";
import type { Evidence } from "@/lib/types";

function sourceMeta(source: Evidence): string {
    const date = source.timestamp
        ? new Date(source.timestamp).toLocaleDateString(undefined, { dateStyle: "medium" })
        : null;
    return [SOURCE_LABELS[source.source], source.author, date].filter(Boolean).join(" · ");
}

export function SourcesList({ sources }: { sources: Evidence[] }) {
    if (sources.length === 0) return null;
    return (
        <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground">Sources</p>
            <ul className="grid gap-2 sm:grid-cols-2">
                {sources.map((source, index) => {
                    const href = safeHttpUrl(source.url);
                    const content = (
                        <>
                            <div className="flex items-center gap-2">
                                {source.cite_id && <Badge variant="outline">{source.cite_id}</Badge>}
                                <span className="truncate text-sm font-medium">{source.title}</span>
                            </div>
                            <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{source.snippet}</p>
                            <p className="mt-1 text-xs text-muted-foreground">{sourceMeta(source)}</p>
                        </>
                    );
                    return (
                        <li key={source.ref}>
                            <FadeIn delay={index * 0.06} y={8}>
                                <TiltCard>
                                    {href ? (
                                        <a
                                            href={href}
                                            target="_blank"
                                            rel="noopener noreferrer"
                                            className="block rounded-xl border bg-card p-3 shadow-sm transition-colors hover:border-primary/40"
                                        >
                                            {content}
                                        </a>
                                    ) : (
                                        <div className="rounded-xl border bg-card p-3 shadow-sm">{content}</div>
                                    )}
                                </TiltCard>
                            </FadeIn>
                        </li>
                    );
                })}
            </ul>
        </div>
    );
}