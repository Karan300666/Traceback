"use client";

import { motion, useTransform, type MotionValue } from "motion/react";
import type { ReactNode } from "react";

interface ParallaxLayerProps {
    x: MotionValue<number>;
    y: MotionValue<number>;
    depth: number;
    className?: string;
    children: ReactNode;
}

export function ParallaxLayer({ x, y, depth, className, children }: ParallaxLayerProps) {
    const translateX = useTransform(x, [-0.5, 0.5], [-depth, depth]);
    const translateY = useTransform(y, [-0.5, 0.5], [-depth, depth]);
    return (
        <motion.div className={className} style={{ x: translateX, y: translateY }}>
            {children}
        </motion.div>
    );
}