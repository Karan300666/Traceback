"use client";

import { CircleAlert, CircleCheck } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";

import { cn } from "@/lib/utils";

interface FormAlertProps {
    variant: "error" | "success";
    message: string | null;
}

export function FormAlert({ variant, message }: FormAlertProps) {
    const isError = variant === "error";
    return (
        <AnimatePresence initial={false}>
            {message && (
                <motion.div
                    key={`${variant}-${message}`}
                    role={isError ? "alert" : "status"}
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: "auto" }}
                    exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: 0.25 }}
                    className="overflow-hidden"
                >
                    <div
                        className={cn(
                            "flex items-start gap-2 rounded-xl border px-3 py-2.5 text-sm",
                            isError ? "border-destructive/30 bg-destructive/5 text-destructive" : "border-brand/40 bg-brand/10",
                        )}
                    >
                        {isError ? (
                            <CircleAlert className="mt-0.5 size-4 shrink-0" />
                        ) : (
                            <CircleCheck className="mt-0.5 size-4 shrink-0 text-brand" />
                        )}
                        <span>{message}</span>
                    </div>
                </motion.div>
            )}
        </AnimatePresence>
    );
}