"use client";

import { LoaderCircle } from "lucide-react";
import { motion } from "motion/react";

import { NetworkHero } from "@/components/three/network-hero";
import { Badge } from "@/components/ui/badge";
import { SOURCE_LABELS } from "@/lib/labels";
import type { Source } from "@/lib/types";

export type PipelinePhase = "planning" | "searching";

interface PipelineStatusProps {
    phase: PipelinePhase;
    sources: Source[];
}

export function PipelineStatus({ phase, sources }: PipelineStatusProps) {
    const names = sources.map((source) => SOURCE_LABELS[source]).join(" and ");
    const label =
        phase === "planning"
            ? "Planning how to find this"
            : `Searching ${names || "your sources"}, then writing and checking the answer`;

    return (
        <motion.div
            role="status"
            aria-live="polite"
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 8 }}
            transition={{ duration: 0.3 }}
            className="overflow-hidden rounded-xl border bg-card/60"
        >
            <div className="relative h-36">
                <NetworkHero working active={phase === "searching" ? sources : []} className="absolute inset-0" />
            </div>
            <div className="flex flex-wrap items-center gap-2 border-t px-3 py-2 text-sm text-muted-foreground">
                <LoaderCircle className="size-4 animate-spin motion-reduce:animate-none" />
                <span>{label}</span>
                {phase === "searching" &&
                    sources.map((source) => (
                        <Badge key={source} variant="secondary">
                            {SOURCE_LABELS[source]}
                        </Badge>
                    ))}
            </div>
        </motion.div>
    );
}