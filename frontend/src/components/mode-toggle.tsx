"use client";

import { Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import type { MouseEvent } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { useHydrated } from "@/hooks/use-hydrated";
import { cn } from "@/lib/utils";

type ViewTransitionDocument = Document & {
    startViewTransition?: (callback: () => void) => { finished: Promise<void> };
};

/**
 * One click switches dark <-> light. The new theme is revealed as a circle growing from the
 * button (View Transitions API, styles in globals.css) while the sun and moon icons rotate into
 * each other. Instant switch when the browser has no View Transitions or the user prefers
 * reduced motion.
 */
export function ModeToggle({ className }: { className?: string }) {
    const { resolvedTheme, setTheme } = useTheme();
    const hydrated = useHydrated(); // the theme is only known in the browser
    const next = resolvedTheme === "dark" ? "light" : "dark";

    function toggle(event: MouseEvent<HTMLButtonElement>) {
        const doc = document as ViewTransitionDocument;
        if (!doc.startViewTransition || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
            setTheme(next);
            return;
        }

        // The reveal circle starts at the button and grows to cover the farthest corner.
        const rect = event.currentTarget.getBoundingClientRect();
        const x = rect.left + rect.width / 2;
        const y = rect.top + rect.height / 2;
        const radius = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
        const root = document.documentElement;
        root.style.setProperty("--theme-x", `${x}px`);
        root.style.setProperty("--theme-y", `${y}px`);
        root.style.setProperty("--theme-radius", `${radius}px`);

        doc.startViewTransition(() => {
            flushSync(() => setTheme(next));
        });
    }

    const label = hydrated ? `Switch to ${next} theme` : "Switch theme";

    return (
        <Button
            type="button"
            variant="outline"
            size="icon"
            onClick={toggle}
            aria-label={label}
            title={label}
            className={cn("relative overflow-hidden", className)}
        >
            <Sun className="size-[1.2rem] scale-100 rotate-0 transition-all duration-500 ease-out dark:scale-0 dark:-rotate-90" />
            <Moon className="absolute size-[1.2rem] scale-0 rotate-90 transition-all duration-500 ease-out dark:scale-100 dark:rotate-0" />
        </Button>
    );
}
