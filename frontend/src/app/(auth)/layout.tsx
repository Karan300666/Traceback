import type { ReactNode } from "react";

import { AuthShell } from "@/components/auth/auth-shell";

export default function AuthLayout({ children }: { children: ReactNode }) {
    // AuthShell draws the form for the current URL and the pages render nothing, but the
    // layout must still render its page segment, or Next.js reports it as dropped.
    return (
        <>
            <AuthShell />
            {children}
        </>
    );
}
