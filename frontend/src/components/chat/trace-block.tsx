import { Search } from "lucide-react";

import { Disclosure } from "@/components/common/disclosure";
import { Badge } from "@/components/ui/badge";
import { ROUTE_LABELS, SOURCE_LABELS, TIME_RANGE_LABELS } from "@/lib/labels";
import type { Plan } from "@/lib/types";

export function TraceBlock({ plan }: { plan: Plan }) {
    return (
        <Disclosure
            trigger={
                <>
                    <Search className="size-4" />
                    <span>How this answer was found</span>
                    <Badge variant="secondary">{ROUTE_LABELS[plan.route]}</Badge>
                </>
            }
        >
            <div className="space-y-3 text-sm">
                <p>{plan.reasoning}</p>
                {plan.steps.length > 0 && (
                    <ul className="space-y-2">
                        {plan.steps.map((step, index) => {
                            const details = [
                                TIME_RANGE_LABELS[step.time_range],
                                step.status ? `status: ${step.status}` : null,
                                step.person ? `person: ${step.person}` : null,
                            ]
                                .filter(Boolean)
                                .join(" · ");
                            return (
                                <li key={index} className="flex flex-wrap items-center gap-2">
                                    <Badge variant="outline">{SOURCE_LABELS[step.source]}</Badge>
                                    <span>{step.keywords.join(", ")}</span>
                                    <span className="text-xs text-muted-foreground">{details}</span>
                                </li>
                            );
                        })}
                    </ul>
                )}
            </div>
        </Disclosure>
    );
}