"use client";

import Link from "next/link";
import { useRef } from "react";

import { HeroFallback } from "@/components/home/hero-fallback";
import { useSceneState } from "@/components/home/home-experience";
import { RollText } from "@/components/home/roll-text";
import { Magnetic } from "@/components/motion/magnetic";
import { Button } from "@/components/ui/button";
import { useHydrated } from "@/hooks/use-hydrated";
import { useWebGLSupport } from "@/hooks/use-webgl-support";
import { gsap, SplitText, useGSAP } from "@/lib/gsap";

export function HeroSection() {
  const section = useRef<HTMLElement>(null);
  const scene = useSceneState();
  const hydrated = useHydrated();
  const webgl = useWebGLSupport();

  useGSAP(
    () => {
      const q = gsap.utils.selector(section);
      let played = false;

      const title = SplitText.create(q("[data-hero-title]"), {
        type: "lines",
        mask: "lines",
        autoSplit: true,
        onSplit(self) {
          gsap.set(self.elements, { autoAlpha: 1 });
          if (played) return;
          played = true;
          return gsap.from(self.lines, { yPercent: 110, duration: 1.2, stagger: 0.1, ease: "expo.out", delay: 0.2 });
        },
      });
      gsap.fromTo(
        q("[data-hero-fade]"),
        { autoAlpha: 0, y: 24 },
        { autoAlpha: 1, y: 0, duration: 0.9, stagger: 0.1, delay: 0.7, ease: "power3.out" },
      );
      gsap.fromTo(q("[data-scroll-hint-inner]"), { autoAlpha: 0 }, { autoAlpha: 1, delay: 1.4, duration: 0.6 });

      gsap
        .timeline({
          defaults: { ease: "none" },
          scrollTrigger: {
            trigger: section.current,
            start: "top top",
            end: "bottom bottom",
            scrub: true,
            onUpdate: (self) => {
              scene.current.hero = self.progress;
            },
          },
        })
        .to(q("[data-hero-intro]"), { autoAlpha: 0, y: -90, duration: 0.28 }, 0.02)
        .to(q("[data-scroll-hint]"), { autoAlpha: 0, duration: 0.06 }, 0)
        .fromTo(q("[data-hero-outro]"), { autoAlpha: 0, y: 48 }, { autoAlpha: 1, y: 0, duration: 0.18 }, 0.78)
        .set({}, {}, 1);

      return () => title.revert();
    },
    { scope: section },
  );

  return (
    <section ref={section} data-scene="hero" className="relative h-[320vh]">
      <div className="sticky top-0 h-svh overflow-hidden">
        {hydrated && !webgl && (
          <HeroFallback className="absolute top-1/2 right-[4%] hidden w-[46%] -translate-y-1/2 opacity-90 lg:block" />
        )}

        <div className="relative mx-auto flex h-full max-w-7xl flex-col justify-end px-6 pt-28 pb-24">
          <div data-hero-intro className="max-w-3xl">
            <p
              data-reveal
              data-hero-fade
              className="mb-6 inline-flex items-center gap-2 rounded-full border bg-background/60 px-3 py-1 text-xs font-medium text-muted-foreground backdrop-blur"
            >
              <span className="size-1.5 rounded-full bg-brand" />
              Agentic search for your workspace
            </p>
            <h1 data-reveal data-hero-title className="text-[clamp(3rem,8.2vw,8.5rem)] leading-[0.92] font-semibold">
              Your work lives everywhere.
            </h1>
            <p data-reveal data-hero-fade className="mt-8 max-w-xl text-lg text-muted-foreground">
              Traceback searches your email, documents, and tickets, pulls the pieces together, and shows exactly where
              every answer came from.
            </p>
            <div data-reveal data-hero-fade className="mt-10 flex flex-wrap items-center gap-3">
              <Magnetic>
                <Button
                  render={<Link href="/signup" className="group" />}
                  nativeButton={false}
                  size="lg"
                  className="h-12 rounded-full px-7 text-base"
                >
                  <RollText>Get started</RollText>
                </Button>
              </Magnetic>
              <Button
                render={<Link href="/login" className="group" />}
                nativeButton={false}
                size="lg"
                variant="outline"
                className="h-12 rounded-full bg-background/60 px-7 text-base backdrop-blur"
              >
                <RollText>Log in</RollText>
              </Button>
            </div>
          </div>

          <div data-hero-outro className="pointer-events-none absolute inset-x-6 bottom-24 mx-auto max-w-7xl opacity-0">
            <p className="font-heading text-[clamp(2.5rem,6vw,6rem)] leading-none font-semibold tracking-tight">
              One answer.
              <br />
              <span className="text-muted-foreground">Every source cited.</span>
            </p>
          </div>
        </div>

        <div data-scroll-hint className="absolute inset-x-0 bottom-6 flex justify-center">
          <div data-reveal data-scroll-hint-inner className="flex flex-col items-center gap-2 text-xs text-muted-foreground">
            <span>Scroll</span>
            <span className="h-10 w-px overflow-hidden bg-border">
              <span className="block size-full animate-[scroll-hint_2s_ease-in-out_infinite] bg-foreground" />
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}