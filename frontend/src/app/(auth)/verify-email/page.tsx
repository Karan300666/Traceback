import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Verify your email",
  referrer: "no-referrer", // the token must never leak to other sites
  robots: { index: false },
};

export default function VerifyEmailPage() {
  return null; // rendered by AuthShell
}