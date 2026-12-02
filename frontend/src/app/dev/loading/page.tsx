import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { BounceLoader } from "@/components/feedback/bounce-loader";

export const metadata: Metadata = { title: "Loading preview", robots: { index: false } };

/** Development only: the loading screen on its own, looping, to look at and tweak. */
export default function LoadingPreview() {
  if (process.env.NODE_ENV === "production") notFound();
  return <BounceLoader fullPage />;
}
