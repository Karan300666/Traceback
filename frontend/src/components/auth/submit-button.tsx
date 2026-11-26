"use client";

import { LoaderCircle } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import type { ComponentProps } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface SubmitButtonProps extends ComponentProps<typeof Button> {
    pending?: boolean;
}

const swap = {
    initial: { opacity: 0, y: 6 },
    animate: { opacity: 1, y: 0 },
    exit: { opacity: 0, y: -6 },
    transition: { duration: 0.15 },
};

export function SubmitButton({ children, pending = false, className, ...props }: SubmitButtonProps) {
    return (
        <motion.div whileHover={{ y: -1 }} whileTap={{ scale: 0.985 }} transition={{ type: "spring", stiffness: 400, damping: 30 }}>
            <Button
                type="submit"
                disabled={pending}
                className={cn("h-12 w-full rounded-xl text-base font-medium transition-colors duration-200", className)}
                {...props}
            >
                <AnimatePresence mode="wait" initial={false}>
                    {pending ? (
                        <motion.span key="pending" className="inline-flex items-center gap-2" {...swap}>
                            <LoaderCircle className="size-4 animate-spin motion-reduce:animate-none" />
                            Please wait
                        </motion.span>
                    ) : (
                        <motion.span key="idle" {...swap}>
                            {children}
                        </motion.span>
                    )}
                </AnimatePresence>
            </Button>
        </motion.div>
    );
}