import type { Metadata } from "next";

import { LostPage } from "@/components/feedback/lost-page";

export const metadata: Metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <LostPage
      fullPage
      title="Page not found (404)"
      banner={["Page not found", "It's not you, it's the URL", "Error 404", "Nothing to see here"]}
      headline="This page went wherever your missing socks go."
      joke="We checked behind the couch, under the bed and inside the dryer. Nothing. Not even a sock."
      primary={{ label: "Back to home", href: "/" }}
      secondary={{ label: "Open chat", href: "/chat" }}
    />
  );
}
