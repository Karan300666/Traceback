"use client";

import { useRef } from "react";

import { SourceGlyph } from "@/components/home/story-panels";
import { SOURCE_PANELS } from "@/lib/home-content";
import { gsap, ScrollTrigger, useGSAP } from "@/lib/gsap";

export function SourcesSection() {
  const root = useRef<HTMLElement>(null);

  useGSAP(
    () => {
      const q = gsap.utils.selector(root);
      const [pin] = q("[data-sources-pin]") as HTMLElement[];
      const [track] = q("[data-sources-track]") as HTMLElement[];
      const [label] = q("[data-source-label]") as HTMLElement[];
      const [bar] = q("[data-sources-progress]") as HTMLElement[];
      const panels = q("[data-source-panel]") as HTMLElement[];
      const distance = () => Math.max(0, track.scrollWidth - window.innerWidth);
      const range = {
        trigger: root.current,
        start: "top top",
        end: () => `+=${distance()}`,
        invalidateOnRefresh: true,
      };

      // Vertical scroll drives the track sideways while the section stays pinned.
      const horizontal = gsap.to(track, {
        x: () => -distance(),
        ease: "none",
        scrollTrigger: {
          ...range,
          pin,
          scrub: 1,
          refreshPriority: 1,
          anticipatePin: 1,
        },
      });

      gsap.fromTo(
        bar,
        { scaleX: 0 },
        {
          scaleX: 1,
          ease: "none",
          transformOrigin: "left center",
          scrollTrigger: { ...range, scrub: true },
        },
      );
      gsap.to(label, {
        xPercent: -25,
        ease: "none",
        scrollTrigger: { ...range, scrub: true },
      });

      let current = label.textContent ?? "";
      panels.forEach((panel) => {
        gsap.fromTo(
          panel,
          { rotateY: -22, scale: 0.88, autoAlpha: 0.3 },
          {
            rotateY: 0,
            scale: 1,
            autoAlpha: 1,
            ease: "none",
            transformPerspective: 1200,
            transformOrigin: "left center",
            scrollTrigger: {
              trigger: panel,
              containerAnimation: horizontal,
              start: "left right",
              end: "left 45%",
              scrub: true,
            },
          },
        );

        const items = panel.querySelectorAll("[data-source-item]");
        if (items.length) {
          gsap.from(items, {
            autoAlpha: 0,
            y: 40,
            rotate: 3,
            stagger: 0.1,
            ease: "none",
            scrollTrigger: {
              trigger: panel,
              containerAnimation: horizontal,
              start: "left 75%",
              end: "left 30%",
              scrub: true,
            },
          });
        }

        // The giant background word scrambles to the active panel's name.
        const name = panel.dataset.name ?? "";
        ScrollTrigger.create({
          trigger: panel,
          containerAnimation: horizontal,
          start: "left 60%",
          end: "right 60%",
          onToggle: (self) => {
            if (!self.isActive || !name || name === current) return;
            current = name;
            gsap.to(label, {
              duration: 0.9,
              overwrite: true,
              scrambleText: {
                text: name,
                chars: "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                speed: 0.6,
              },
            });
          },
        });
      });
    },
    { scope: root },
  );

  return (
    <section
      ref={root}
      data-scene="sources"
      aria-labelledby="sources-title"
      className="relative"
    >
      <div data-sources-pin className="relative flex h-svh flex-col overflow-hidden">
        {/* Its own row above the track, so the sliding cards never pass over it. */}
        <div className="relative z-10 shrink-0 px-6 pt-24 sm:px-10 [@media(max-height:760px)]:pt-16">
          <p
            data-scramble
            className="text-sm font-medium text-muted-foreground"
          >
            Connected sources
          </p>
          <h2
            id="sources-title"
            className="mt-3 text-3xl font-semibold sm:text-4xl [@media(max-height:760px)]:mt-1 [@media(max-height:760px)]:text-3xl"
          >
            Three apps. One question.
          </h2>
        </div>

        <p
          data-source-label
          aria-hidden="true"
          className="pointer-events-none absolute bottom-[6vh] left-6 font-heading text-[clamp(6rem,20vw,22rem)] leading-none font-semibold tracking-tighter whitespace-nowrap text-foreground/[0.07] select-none"
        >
          Gmail
        </p>

        <div
          data-sources-track
          className="flex min-h-0 w-max flex-1 items-center gap-[5vw] pr-[8vw] pl-[45vw]"
        >
          {SOURCE_PANELS.map((panel) => (
            <article
              key={panel.source}
              data-source-panel
              data-name={panel.name}
              className="w-[min(80vw,30rem)] shrink-0 rounded-[2rem] border bg-card/85 p-7 shadow-xl shadow-black/5 backdrop-blur-sm sm:p-9 [@media(max-height:760px)]:p-6 dark:shadow-black/40"
            >
              <div className="flex items-center justify-between">
                <SourceGlyph source={panel.source} className="size-11" />
                <span className="font-heading text-sm text-muted-foreground">
                  {panel.number}
                </span>
              </div>
              <h3 className="mt-8 text-5xl font-semibold [@media(max-height:760px)]:mt-4 [@media(max-height:760px)]:text-4xl">{panel.name}</h3>
              <p className="mt-3 text-muted-foreground">{panel.body}</p>
              <ul className="mt-8 space-y-2 [@media(max-height:760px)]:mt-4">
                {panel.items.map((item) => (
                  <li
                    key={item.title}
                    data-source-item
                    className="flex items-center justify-between gap-3 rounded-xl border bg-background/60 px-4 py-3 text-sm"
                  >
                    <span className="truncate font-medium">{item.title}</span>
                    <span className="shrink-0 text-xs text-muted-foreground">
                      {item.meta}
                    </span>
                  </li>
                ))}
              </ul>
            </article>
          ))}

          <p className="font-heading text-[clamp(2.5rem,5vw,4.5rem)] leading-[1.02] font-semibold tracking-tight">
            Searched live.
            <br />
            <span className="text-muted-foreground">Never bulk-copied.</span>
          </p>
          <p className="mt-6 max-w-sm text-muted-foreground">
            Traceback uses each app&apos;s own search when you ask, so answers
            stay current and nothing is indexed in advance.
          </p>
        </div>

        <div
          className="absolute inset-x-6 bottom-8 h-px bg-border sm:inset-x-10"
          aria-hidden="true"
        >
          <div data-sources-progress className="h-full bg-foreground" />
        </div>
      </div>
    </section>
  );
}
