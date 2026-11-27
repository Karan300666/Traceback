"use client";

import { useEffect } from "react";

import { ErrorState } from "@/components/common/error-state";

/** Keeps the sidebar visible when one conversation fails to load. */
export default function ConversationError({
    error,
    reset,
}: {
    error: Error & { digest?: string };
    reset: () => void;
}) {
    useEffect(() => {
        console.error(error);
    }, [error]);

    return (
        <ErrorState
            title="This conversation could not be loaded"
            description="The server did not respond. Try again in a moment."
            reference={error.digest}
            onRetry={reset}
        />
    );
}
