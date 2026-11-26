"use client";

import { ChevronDown } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";

interface DisclosureProps {
    trigger: ReactNode;
    children: ReactNode;
    defaultOpen?: boolean;
    className?: string;
}

export function Disclosure({ trigger, children, defaultOpen = false, className }: DisclosureProps) {
    const [open, setOpen] = useState(defaultOpen);
    const panelId = useId();

    return (
        <div className={cn("rounded-xl border bg-card/60", className)}>
            <button
                type="button"
                aria-expanded={open}
                aria-controls={panelId}
                onClick={() => setOpen((value) => !value)}
                className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-sm text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            >
                {trigger}
                <ChevronDown
                    className={cn(
                        "ml-auto size-4 transition-transform duration-300 motion-reduce:transition-none",
                        open && "rotate-180",
                    )}
                />
            </button>
            <div
                id={panelId}
                inert={!open}
                className={cn(
                    "grid transition-[grid-template-rows] duration-300 ease-out motion-reduce:transition-none",
                    open ? "grid-rows-[1fr]" : "grid-rows-[0fr]",
                )}
            >
                <div className="overflow-hidden">
                    <div className="border-t px-3 py-3">{children}</div>
                </div>
            </div>
        </div>
    );
}