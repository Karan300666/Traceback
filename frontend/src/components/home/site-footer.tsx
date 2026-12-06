"use client";

import Link from "next/link";
import { useRef, useSyncExternalStore } from "react";

import { Logo } from "@/components/brand/logo";
import { RollText } from "@/components/home/roll-text";
import { ModeToggle } from "@/components/mode-toggle";
import { useScrollTo } from "@/hooks/use-scroll-to";
import { gsap, SplitText, useGSAP } from "@/lib/gsap";
import { PRIVACY_PATH, TERMS_PATH } from "@/lib/legal";

const LINK =
  "group w-fit text-sm text-muted-foreground transition-colors hover:text-foreground";

const subscribeNever = () => () => {};
const currentYear = () => new Date().getFullYear();
const noYearOnServer = () => null;

export function SiteFooter() {
  const root = useRef<HTMLElement>(null);
  const scrollTo = useScrollTo();
  // Read in the browser only: the page is prerendered, so a build-time year would go stale.
  const year = useSyncExternalStore(subscribeNever, currentYear, noYearOnServer);

  useGSAP(
    () => {
      const [wordmark] = gsap.utils.selector(root)("[data-wordmark]");
      const split = SplitText.create(wordmark, {
        type: "chars",
        mask: "chars",
      });
      gsap.from(split.chars, {
        yPercent: 100,
        ease: "none",
        stagger: 0.05,
        scrollTrigger: {
          trigger: root.current,
          start: "top 85%",
          end: "bottom bottom",
          scrub: true,
        },
      });
      return () => split.revert();
    },
    { scope: root },
  );

  return (
    <footer
      ref={root}
      data-scene="footer"
      className="relative overflow-hidden border-t"
    >
      <div className="mx-auto grid max-w-7xl gap-12 px-6 pt-20 pb-12 md:grid-cols-[2fr_1fr_1fr_1fr]">
        <div>
          <Logo className="text-lg" />
          <p className="mt-4 max-w-sm text-muted-foreground">
            Answers with receipts, built from your email, documents, and
            tickets.
          </p>
        </div>
        <div className="flex flex-col gap-3">
          <p className="text-sm font-medium">Product</p>
          <button
            type="button"
            onClick={() => scrollTo("#how")}
            className={LINK}
          >
            <RollText>How it works</RollText>
          </button>
          <Link href="/chat" className={LINK}>
            <RollText>Open the app</RollText>
          </Link>
        </div>
        <div className="flex flex-col gap-3">
          <p className="text-sm font-medium">Account</p>
          <Link href="/login" className={LINK}>
            <RollText>Log in</RollText>
          </Link>
          <Link href="/signup" className={LINK}>
            <RollText>Create account</RollText>
          </Link>
        </div>
        <div className="flex flex-col gap-3">
          <p className="text-sm font-medium">Legal</p>
          <Link href={PRIVACY_PATH} className={LINK}>
            <RollText>Privacy Policy</RollText>
          </Link>
          <Link href={TERMS_PATH} className={LINK}>
            <RollText>Terms of Service</RollText>
          </Link>
        </div>
      </div>

      <div className="mx-auto max-w-7xl px-6">
        <p
          data-wordmark
          aria-hidden="true"
          className="font-heading text-[clamp(4rem,17vw,17rem)] leading-[0.8] font-semibold tracking-tighter whitespace-nowrap select-none"
        >
          Traceback
        </p>
      </div>
      <div className="space-y-1">
        <p>© {year ?? ""} Traceback</p>
        <p className="max-w-xl text-xs">
          To write an answer, the relevant search results are sent to our AI
          provider. Your conversations are saved to your account.
        </p>
      </div>
    </footer>
  );
}
