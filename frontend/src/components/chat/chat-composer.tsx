import { Send } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

export function ChatComposer() {
    return (
        <div className="shrink-0 bg-background px-4 pt-2 pb-3">
            <form className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border bg-card p-2 shadow-sm transition-shadow focus-within:ring-2 focus-within:ring-ring/40">
                <Textarea
                    name="question"
                    rows={1}
                    placeholder="Ask about your projects"
                    className="max-h-40 min-h-10 resize-none border-0 bg-transparent shadow-none focus-visible:ring-0 dark:bg-transparent"
                />
                <Button type="submit" size="icon" className="rounded-xl" aria-label="Send">
                    <Send />
                </Button>
            </form>
            <p className="mx-auto mt-2 max-w-3xl text-center text-xs text-muted-foreground">
                Answers are built from your connected sources. Underlined sentences could not be verified.
            </p>
        </div>
    );
}