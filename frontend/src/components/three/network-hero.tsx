"use client";

import { useReducedMotion } from "motion/react";
import dynamic from "next/dynamic";
import { useTheme } from "next-themes";

import { NetworkFallback } from "@/components/three/network-fallback";
import { useWebGLSupport } from "@/hooks/use-webgl-support";
import type { Source } from "@/lib/types";

const NetworkScene = dynamic(
    () => import("@/components/three/network-scene").then((module) => module.NetworkScene),
    { ssr: false, loading: () => <NetworkFallback /> },
);

interface NetworkHeroProps {
    active?: Source[];
    working?: boolean;
    className?: string;
}

export function NetworkHero({ active = [], working = false, className }: NetworkHeroProps) {
    const reducedMotion = useReducedMotion();
    const webgl = useWebGLSupport();
    const { resolvedTheme } = useTheme();

    if (reducedMotion || !webgl) {
        return <NetworkFallback active={active} className={className} />;
    }
    return (
        <NetworkScene active={active} working={working} dark={resolvedTheme === "dark"} className={className} />
    );
}