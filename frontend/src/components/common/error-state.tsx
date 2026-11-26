"use client";

import { TriangleAlert } from "lucide-react";

import { Button } from "@/components/ui/button";

interface ErrorStateProps {
    title: string;
    description: string;
    reference?: string;
    onRetry?: () => void;
}

export function ErrorState({ title, description, reference, onRetry }: ErrorStateProps) {
    return (
        <div role="alert" className="mx-auto flex max-w-md flex-1 flex-col items-center justify-center gap-4 p-6 text-center">
            <div className="rounded-full bg-destructive/10 p-3 text-destructive">
                <TriangleAlert className="size-6" />
            </div>
            <div className="space-y-1">
                <h2 className="text-lg font-semibold">{title}</h2>
                <p className="text-sm text-muted-foreground">{description}</p>
            </div>
            {onRetry && <Button onClick={onRetry}>Try again</Button>}
            {reference && <p className="text-xs text-muted-foreground">Reference: {reference}</p>}
        </div>
    );
}