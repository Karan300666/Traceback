"use client";

import { useEffect } from "react";

import { ErrorState } from "@/components/common/error-state";

export default function RootError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
    useEffect(() => {
        console.error(error); // later: send to error tracking
    }, [error]);

    return (
        <div className="flex min-h-svh">
            <ErrorState
                title="Something went wrong"
                description="We could not load this page. Try again, and if it keeps happening, share the reference below."
                reference={error.digest}
                onRetry={reset}
            />
        </div>
    );
}