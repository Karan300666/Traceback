import type { ReactNode } from "react";

import { SettingsNav } from "@/components/settings/settings-nav";

export default function SettingsLayout({ children }: { children: ReactNode }) {
  return (
    // min-h-0: without it this flex child cannot shrink below its content, so inside the
    // fixed-height app area it never scrolls and everything below the fold is cut off (phones).
    <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
      <div className="mx-auto max-w-2xl space-y-6 px-4 py-6 sm:py-10">
        <SettingsNav />
        {children}
      </div>
    </div>
  );
}