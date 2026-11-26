"use client";

import { useTheme } from "next-themes";
import { flushSync } from "react-dom";
import { Moon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { MouseEvent } from "react";

type ViewTransitionDocument = Document & {
    startViewTransition?: (callback: () => void) => {
        ready: Promise<void>;
        finished: Promise<void>;
    };
};

export function ThemeToggle() {
    const { resolvedTheme, setTheme } = useTheme();

    function toggleTheme(event: MouseEvent<HTMLButtonElement>) {
        const nextTheme = resolvedTheme === "dark" ? "light" : "dark";

        const doc = document as ViewTransitionDocument;

        if (
            !doc.startViewTransition ||
            window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ) {
            setTheme(nextTheme);
            return;
        }

        const rect = event.currentTarget.getBoundingClientRect();
        const x = rect.left + rect.width / 2;
        const y = rect.top + rect.height / 2;
        const radius = Math.hypot(
            Math.max(x, window.innerWidth - x),
            Math.max(y, window.innerHeight - y),
        );

        const root = document.documentElement;
        root.style.setProperty("--theme-x", `${x}px`);
        root.style.setProperty("--theme-y", `${y}px`);
        root.style.setProperty("--theme-radius", `${radius}px`);

        doc.startViewTransition(() => {
            flushSync(() => {
                setTheme(nextTheme);
            });
        });
    }

    return (
        <Button
            type="button"
            variant="outline"
            size="icon"
            onClick={toggleTheme}
            aria-label="Toggle color theme"
            title="Toggle color theme"
            className="relative size-10 overflow-hidden rounded-full border-border/70 bg-background/80 backdrop-blur"
        >
            <Sun className="size-[18px] rotate-0 scale-100 transition-all duration-300 dark:-rotate-90 dark:scale-0" />
            <Moon className="absolute size-[18px] rotate-90 scale-0 transition-all duration-300 dark:rotate-0 dark:scale-100" />
        </Button>
    );
}