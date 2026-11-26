"use client";

import { useRef } from "react";

import { FeatureVisual } from "@/components/home/feature-visuals";
import { FEATURES } from "@/lib/home-content";
import { gsap, useGSAP } from "@/lib/gsap";

export function FeaturesSection() {
  const root = useRef<HTMLElement>(null);

  useGSAP(
    () => {
      const q = gsap.utils.selector(root);
      const cards = q("[data-stack-card]") as HTMLElement[];
      const inners = q("[data-stack-inner]") as HTMLElement[];
      const shades = q("[data-stack-shade]") as HTMLElement[];

      // As the next card slides over, the current one scales back and darkens.
      cards.forEach((_, index) => {
        const next = cards[index + 1];
        if (!next) return;
        gsap
          .timeline({ scrollTrigger: { trigger: next, start: "top bottom", end: "top top+=120", scrub: true } })
          .to(inners[index], { scale: 0.92, rotateX: 4, transformPerspective: 1000, ease: "none" }, 0)
          .to(shades[index], { opacity: 0.55, ease: "none" }, 0);
      });

      inners.forEach((inner) => {
        gsap.from(inner.querySelectorAll("[data-stack-item]"), {
          autoAlpha: 0,
          y: 30,
          stagger: 0.08,
          duration: 0.8,
          ease: "power3.out",
          scrollTrigger: { trigger: inner, start: "top 75%" },
        });
      });
    },
    { scope: root },
  );

  return (
    <section ref={root} data-scene="features" className="relative py-32">
      <div className="mx-auto max-w-7xl px-6">
        <p data-scramble className="text-sm font-medium text-muted-foreground">
          What you get
        </p>
        <h2 data-reveal data-split-lines className="mt-4 max-w-3xl text-[clamp(2.5rem,5.5vw,5rem)] leading-[0.98] font-semibold">
          Built to be trusted, not just impressive.
        </h2>
      </div>

      <div data-clip-reveal className="mx-auto mt-20 max-w-7xl px-6">
        {FEATURES.map((feature, index) => (
          <div
            key={feature.number}
            data-stack-card
            className="sticky pb-[8vh]"
            style={{ top: `calc(5.5rem + ${index * 1.25}rem)` }}
          >
            <article
              data-stack-inner
              className="relative grid min-h-[60vh] origin-top overflow-hidden rounded-[2rem] border bg-card p-8 shadow-2xl shadow-black/5 sm:p-12 lg:grid-cols-2 lg:gap-16 dark:shadow-black/50"
            >
              <div className="flex flex-col">
                <span className="font-heading text-sm text-muted-foreground">{feature.number}</span>
                <h3 data-scramble className="mt-auto pt-10 text-4xl font-semibold sm:text-5xl">
                  {feature.title}
                </h3>
                <p className="mt-4 max-w-md text-lg text-muted-foreground">{feature.body}</p>
              </div>
              <div className="mt-10 flex items-center lg:mt-0">
                <div className="w-full space-y-3">
                  <FeatureVisual kind={feature.visual} />
                </div>
              </div>
              <div data-stack-shade aria-hidden="true" className="pointer-events-none absolute inset-0 bg-background opacity-0" />
            </article>
          </div>
        ))}
      </div>
    </section>
  );
}