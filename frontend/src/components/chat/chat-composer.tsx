"use client";

import { Send } from "lucide-react";
import { useState, type FormEvent, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

/** The backend rejects longer questions (AskMessage.question max_length). */
export const MAX_QUESTION_CHARS = 2000;

interface ChatComposerProps {
    /** Returns false when the question was not sent, so the text is kept. */
    onSend: (question: string) => boolean;
    disabled?: boolean;
    /** Shown instead of the default hint while sending is paused. */
    hint?: string | null;
}

export function ChatComposer({ onSend, disabled = false, hint = null }: ChatComposerProps) {
    const [value, setValue] = useState("");
    const empty = value.trim().length === 0;

    function submit() {
        if (disabled || empty) return;
        if (onSend(value)) setValue("");
    }

    function onSubmit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        submit();
    }

    function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
        // Enter sends, Shift+Enter adds a line; never send while an IME is composing.
        if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            submit();
        }
    }

    return (
        <div className="shrink-0 bg-background px-4 pt-2 pb-3">
            <form
                onSubmit={onSubmit}
                className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border bg-card p-2 shadow-sm transition-shadow focus-within:ring-2 focus-within:ring-ring/40"
            >
                <Textarea
                    name="question"
                    rows={1}
                    value={value}
                    onChange={(event) => setValue(event.target.value)}
                    onKeyDown={onKeyDown}
                    maxLength={MAX_QUESTION_CHARS}
                    placeholder="Ask about your projects"
                    aria-label="Your question"
                    // Long questions still scroll (wheel, touch, caret); the scrollbar is hidden.
                    className="max-h-40 min-h-10 resize-none [scrollbar-width:none] [&::-webkit-scrollbar]:hidden border-0 bg-transparent shadow-none focus-visible:ring-0 dark:bg-transparent"
                />
                <Button type="submit" size="icon" className="rounded-xl" aria-label="Send" disabled={disabled || empty}>
                    <Send />
                </Button>
            </form>
            <p className="mx-auto mt-2 max-w-3xl text-center text-xs text-muted-foreground" aria-live="polite">
                {hint ?? "Answers are built from your connected sources. Underlined sentences could not be verified."}
            </p>
        </div>
    );
}
