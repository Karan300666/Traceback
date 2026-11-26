"use client";

import { FadeIn } from "@/components/motion/fade-in";
import { NetworkHero } from "@/components/three/network-hero";
import { Button } from "@/components/ui/button";

const SUGGESTIONS = [
    "What are the blockers on Project X?",
    "Summarize my project status this week",
    "Did any deadlines change recently?",
];

export function ChatEmptyState({ onSelect }: { onSelect?: (question: string) => void }) {
    return (
        <div className="mx-auto flex min-h-full max-w-2xl flex-col items-center justify-center gap-6 px-4 py-8 text-center">
            <div className="relative h-56 w-full">
                <NetworkHero className="absolute inset-0" />
            </div>
            <FadeIn delay={0.1}>
                <h1 className="text-2xl font-semibold tracking-tight">What do you want to know?</h1>
                <p className="mt-2 text-muted-foreground">
                    Ask about your projects. Answers link back to the email, page, or ticket they came from.
                </p>
            </FadeIn>
            <div className="flex flex-wrap justify-center gap-2">
                {SUGGESTIONS.map((question, index) => (
                    <FadeIn key={question} delay={0.2 + index * 0.07} y={8}>
                        <Button variant="outline" size="sm" className="rounded-full" onClick={() => onSelect?.(question)}>
                            {question}
                        </Button>
                    </FadeIn>
                ))}
            </div>
        </div>
    );
}