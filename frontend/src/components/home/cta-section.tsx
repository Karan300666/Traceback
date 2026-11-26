"use client";

import Link from "next/link";
import { useRef } from "react";

import { RollText } from "@/components/home/roll-text";
import { Magnetic } from "@/components/motion/magnetic";
import { Button } from "@/components/ui/button";
import { gsap, SplitText, useGSAP } from "@/lib/gsap";

export function CtaSection() {
  const root = useRef<HTMLElement>(null);

  useGSAP(
    () => {
      const q = gsap.utils.selector(root);
      const [text] = q("[data-cta-text]");
      const [actions] = q("[data-cta-actions]");
      const split = SplitText.create(text, { type: "words" });

      gsap.fromTo(
        split.words,
        { opacity: 0.15 },
        { opacity: 1, ease: "none", stagger: 0.1, scrollTrigger: { trigger: text, start: "top 80%", end: "bottom 45%", scrub: true } },
      );
      gsap.fromTo(
        actions,
        { autoAlpha: 0, y: 30 },
        { autoAlpha: 1, y: 0, duration: 0.8, ease: "power3.out", scrollTrigger: { trigger: actions, start: "top 92%" } },
      );
      return () => split.revert();
    },
    { scope: root },
  );

  return (
    <section ref={root} data-scene="cta" className="px-4 py-24 sm:px-6">
      <div data-clip-reveal className="mx-auto max-w-7xl rounded-[2.5rem] border bg-card/30 px-6 py-28 sm:px-12">
        <p data-scramble className="text-sm font-medium text-muted-foreground">
          Get started
        </p>
        <p data-cta-text className="mt-6 max-w-4xl font-heading text-[clamp(2.5rem,6vw,6rem)] leading-[1.02] font-semibold tracking-tight">
          Stop searching three apps. Ask once, and see exactly where the answer came from.
        </p>
        <div data-reveal data-cta-actions className="mt-14 flex flex-wrap items-center gap-3">
          <Magnetic>
            <Button
              render={<Link href="/signup" className="group" />}
              nativeButton={false}
              size="lg"
              className="h-14 rounded-full px-9 text-base"
            >
              <RollText>Create your account</RollText>
            </Button>
          </Magnetic>
          <Button
            render={<Link href="/login" className="group" />}
            nativeButton={false}
            size="lg"
            variant="ghost"
            className="h-14 rounded-full px-7 text-base"
          >
            <RollText>I already have one</RollText>
          </Button>
        </div>
      </div>
    </section>
  );
}