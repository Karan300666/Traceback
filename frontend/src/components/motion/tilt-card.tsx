"use client";

import { motion, useMotionValue, useReducedMotion, useSpring, useTransform } from "motion/react";
import type { PointerEvent, ReactNode } from "react";

interface TiltCardProps {
    children: ReactNode;
    className?: string;
    maxTilt?: number;
}

const SPRING = { stiffness: 220, damping: 22, mass: 0.6 };

export function TiltCard({ children, className, maxTilt = 6 }: TiltCardProps) {
    const reduced = useReducedMotion();
    const pointerX = useMotionValue(0.5);
    const pointerY = useMotionValue(0.5);
    const rotateY = useSpring(useTransform(pointerX, [0, 1], [-maxTilt, maxTilt]), SPRING);
    const rotateX = useSpring(useTransform(pointerY, [0, 1], [maxTilt, -maxTilt]), SPRING);

    function handleMove(event: PointerEvent<HTMLDivElement>) {
        if (reduced || event.pointerType !== "mouse") return;
        const rect = event.currentTarget.getBoundingClientRect();
        pointerX.set((event.clientX - rect.left) / rect.width);
        pointerY.set((event.clientY - rect.top) / rect.height);
    }

    function reset() {
        pointerX.set(0.5);
        pointerY.set(0.5);
    }

    return (
        <motion.div
            className={className}
            onPointerMove={handleMove}
            onPointerLeave={reset}
            whileHover={reduced ? undefined : { y: -2 }}
            style={{ rotateX, rotateY, transformPerspective: 900 }}
        >
            {children}
        </motion.div>
    );
}