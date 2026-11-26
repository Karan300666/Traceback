"use client";

import { motion } from "motion/react";

interface RevealTextProps {
    lines: string[];
    className?: string;
    delay?: number;
}

export function RevealText({ lines, className, delay = 0 }: RevealTextProps) {
    return (
        <h1 className={className}>
            {lines.map((line, index) => (
                <span key={line} className="block overflow-hidden pb-[0.1em]">
                    <motion.span
                        className="block"
                        initial={{ y: "105%" }}
                        animate={{ y: 0 }}
                        transition={{ duration: 0.7, delay: delay + index * 0.12, ease: [0.22, 1, 0.36, 1] }}
                    >
                        {line}
                    </motion.span>
                </span>
            ))}
        </h1>
    );
}