import type { Metadata } from "next";

export const metadata: Metadata = { title: "Create account" };

// The form is rendered by AuthShell in the layout, so the page itself renders nothing.
export default function SignupPage() {
    return null;
}