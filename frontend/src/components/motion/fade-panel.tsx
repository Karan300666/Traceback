"use client";

import { motion } from "motion/react";
import type { ReactNode } from "react";

export function FadePanel({ children, className }: { children: ReactNode; className?: string }) {
    return (
        <motion.div className={className} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.2 }}>
            {children}
        </motion.div>
    );
}