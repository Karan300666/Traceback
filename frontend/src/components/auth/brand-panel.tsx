"use client";

import { motion, useMotionTemplate } from "motion/react";
import { useRef } from "react";

import { BrandIllustration } from "@/components/auth/brand-illustration";
import { Logo } from "@/components/brand/logo";
import { FadeIn } from "@/components/motion/fade-in";
import { RevealText } from "@/components/motion/reveal-text";
import { useCursorTracking } from "@/hooks/use-cursor-tracking";

export function BrandPanel() {
    const ref = useRef<HTMLElement>(null);
    const { px, py, x, y } = useCursorTracking(ref);
    const reveal = useMotionTemplate`radial-gradient(220px circle at ${px}px ${py}px, black, transparent)`;

    return (
        <aside
            ref={ref}
            className="relative hidden h-svh flex-col overflow-hidden bg-brand-panel p-12 lg:sticky lg:top-0 lg:flex xl:p-16"
        >
            {/* Dot grid. The violet dots only show near the cursor. */}
            <div aria-hidden="true" className="bg-dots absolute inset-0 opacity-50" />
            <motion.div
                aria-hidden="true"
                className="bg-dots-brand absolute inset-0"
                style={{ maskImage: reveal, WebkitMaskImage: reveal }}
            />

            <FadeIn className="relative">
                <Logo className="text-lg" />
            </FadeIn>

            <div className="relative mt-5 max-w-xl">
                <RevealText
                    lines={["Intelligence"]}
                    delay={0.15}
                    className="font-heading text-[clamp(3rem,5.2vw,5.5rem)] leading-[0.98] font-semibold tracking-tight"
                />
                <FadeIn delay={0.55}>
                    <p className="mt-2 max-w-md text-md text-muted-foreground">
                        Your entire workspace, connected by AI. Search across Gmail, Jira, and Notion, connect the dots, and get instant answers from your work context.

                        Stop searching. Start knowing.
                    </p>
                </FadeIn>
            </div>

            <div className="relative mt-8 min-h-0 flex-1 [container-type:size]">
                <div className="flex size-full items-center justify-center">
                    <BrandIllustration x={x} y={y} />
                </div>
            </div>
        </aside>
    );
}