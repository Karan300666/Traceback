"use client";

import { Check, Copy } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { notify } from "@/lib/notify";
import { cn } from "@/lib/utils";

const COPIED_MS = 2000;

export function CopyButton({ text, label = "Copy", className }: { text: string; label?: string; className?: string }) {
    const [copied, setCopied] = useState(false);

    async function copy() {
        try {
            await navigator.clipboard.writeText(text);
            setCopied(true);
            window.setTimeout(() => setCopied(false), COPIED_MS);
        } catch {
            notify.error("Could not copy", "Your browser blocked access to the clipboard.");
        }
    }

    return (
        <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={copy}
            aria-label={copied ? "Copied" : label}
            title={copied ? "Copied" : label}
            className={cn("size-7 rounded-md text-muted-foreground hover:text-foreground", className)}
        >
            {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
            <span className="sr-only" aria-live="polite">
                {copied ? "Copied" : ""}
            </span>
        </Button>
    );
}
