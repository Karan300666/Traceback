import type { Metadata } from "next";

import { Logo } from "@/components/brand/logo";
import { PlugScene } from "@/components/unavailable/plug-scene";

export const metadata: Metadata = { title: "Unplugged", robots: { index: false } };

/**
 * Shown when a server-side page load finds the backend down. Outside the (app) layout, which
 * needs the backend; static, so it renders even then. The scene reads ?from= itself.
 */
export default function UnavailablePage() {
  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-6 overflow-x-hidden px-4 py-12 text-center">
      <Logo className="text-base" />
      <div className="space-y-2">
        <h1 className="font-heading text-3xl font-semibold tracking-tight sm:text-4xl">Traceback is unplugged</h1>
        <p className="mx-auto max-w-md text-muted-foreground">
          We can&apos;t reach our server right now. Plug it back in, or sit tight and we&apos;ll keep checking for you.
        </p>
      </div>
      <PlugScene />
      <p className="text-xs text-muted-foreground">If this lasts more than a few minutes, try again later.</p>
    </main>
  );
}
