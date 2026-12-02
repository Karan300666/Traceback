import type { Metadata } from "next";
import { Suspense } from "react";

import { AccountDeletedNotice } from "@/components/home/account-deleted-notice";
import { CtaSection } from "@/components/home/cta-section";
import { FeaturesSection } from "@/components/home/features-section";
import { HeroSection } from "@/components/home/hero-section";
import { HomeExperience } from "@/components/home/home-experience";
import { SiteFooter } from "@/components/home/site-footer";
import { SourcesSection } from "@/components/home/sources-section";
import { StorySection } from "@/components/home/story-section";

export const metadata: Metadata = {
  title: "Traceback · Answers with receipts",
  description: "Ask about your projects and get answers that link back to the email, page, or ticket they came from.",
};

export default function HomePage() {
  return (
    <HomeExperience>
      <Suspense fallback={null}>
        <AccountDeletedNotice />
      </Suspense>
      <HeroSection />
      <SourcesSection />
      <StorySection />
      <FeaturesSection />
      <CtaSection />
      <SiteFooter />
    </HomeExperience>
  );
}