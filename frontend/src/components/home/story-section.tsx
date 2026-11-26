"use client";

import { useRef } from "react";

import { MockWindow } from "@/components/home/mock-window";
import { STORY_PANELS } from "@/components/home/story-panels";
import { STORY_STEPS } from "@/lib/home-content";
import { gsap, SplitText, useGSAP } from "@/lib/gsap";

export function StorySection() {
  const root = useRef<HTMLElement>(null);

  useGSAP(
    () => {
      const q = gsap.utils.selector(root);
      const texts = q("[data-step-text]");
      const panels = q("[data-step-panel]");
      const bars = q("[data-step-bar]");
      const question = SplitText.create(q("[data-question]"), { type: "words,chars" });

      gsap.set([...texts.slice(1), ...panels.slice(1)], { autoAlpha: 0, y: 40 });
      gsap.set(bars, { scaleX: 0, transformOrigin: "left center" });
      gsap.set(question.chars, { autoAlpha: 0 });

      const tl = gsap.timeline({
        defaults: { ease: "none" },
        scrollTrigger: { trigger: root.current, start: "top top", end: "bottom bottom", scrub: 0.8 },
      });

      tl.to(question.chars, { autoAlpha: 1, duration: 0.02, stagger: 0.018 }, 0.05).to(bars[0], { scaleX: 1, duration: 0.95 }, 0);

      for (let i = 1; i < texts.length; i += 1) {
        tl.to([texts[i - 1], panels[i - 1]], { autoAlpha: 0, y: -40, duration: 0.2 }, i - 0.12)
          .to([texts[i], panels[i]], { autoAlpha: 1, y: 0, duration: 0.25, ease: "power2.out" }, i + 0.05)
          .to(bars[i], { scaleX: 1, duration: 0.85 }, i + 0.1);
      }

      tl.from(q("[data-plan-row]"), { autoAlpha: 0, x: -28, duration: 0.2, stagger: 0.12, ease: "power2.out" }, 1.25)
        .from(
          q("[data-search-card]"),
          {
            autoAlpha: 0,
            y: 70,
            scale: 0.92,
            rotate: (index: number) => [-7, 5, -3][index] ?? 0,
            duration: 0.3,
            stagger: 0.12,
            ease: "power3.out",
          },
          2.2,
        )
        .fromTo(q("[data-scan]"), { top: "0%", autoAlpha: 0 }, { top: "100%", autoAlpha: 1, duration: 0.45 }, 2.35)
        .to(q("[data-scan]"), { autoAlpha: 0, duration: 0.08 }, 2.8)
        .from(q("[data-answer-sentence]"), { autoAlpha: 0, y: 12, duration: 0.18, stagger: 0.16 }, 3.2)
        .from(q("[data-cite]"), { scale: 0, duration: 0.14, stagger: 0.16, ease: "back.out(3)" }, 3.32)
        .fromTo(q("[data-flag-line]"), { backgroundSize: "0% 2px" }, { backgroundSize: "100% 2px", duration: 0.25 }, 3.6)
        .from(q("[data-flag-tag]"), { autoAlpha: 0, x: -6, duration: 0.12 }, 3.82)
        .set({}, {}, 4);

      return () => question.revert();
    },
    { scope: root },
  );

  return (
    <section ref={root} id="how" data-scene="story" className="relative h-[420vh]">
      <div className="sticky top-0 flex h-svh items-center overflow-hidden">
        <div className="mx-auto grid w-full max-w-7xl items-center gap-10 px-6 lg:grid-cols-[1fr_1.15fr] lg:gap-20">
          <div>
            <p data-scramble className="text-sm font-medium text-muted-foreground">
              How it works
            </p>
            <div className="relative mt-6 h-56 sm:h-64">
              {STORY_STEPS.map((step, index) => (
                <div key={step.number} data-step-text data-reveal={index > 0 ? "" : undefined} className="absolute inset-0">
                  <p className="font-heading text-6xl font-semibold text-brand sm:text-7xl">{step.number}</p>
                  <h2 className="mt-3 text-4xl font-semibold sm:text-5xl">{step.title}</h2>
                  <p className="mt-4 max-w-md text-muted-foreground">{step.body}</p>
                </div>
              ))}
            </div>
            <div className="mt-8 flex gap-2" aria-hidden="true">
              {STORY_STEPS.map((step) => (
                <span key={step.number} className="h-1 flex-1 overflow-hidden rounded-full bg-border">
                  <span data-step-bar className="block h-full bg-foreground" />
                </span>
              ))}
            </div>
          </div>

          <MockWindow bodyClassName="h-[360px] sm:h-[420px]">
            {STORY_PANELS.map((Panel, index) => (
              <div
                key={STORY_STEPS[index].number}
                data-step-panel
                data-reveal={index > 0 ? "" : undefined}
                className="absolute inset-0 p-5 sm:p-6"
              >
                <Panel />
              </div>
            ))}
          </MockWindow>
        </div>
      </div>
    </section>
  );
}