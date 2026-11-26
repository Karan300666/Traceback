"use client";

import dynamic from "next/dynamic";
import { useTheme } from "next-themes";
import { createContext, useContext, useEffect, useRef, type ReactNode, type RefObject } from "react";

import { createSceneState, POSES, type SceneName, type SceneState } from "@/components/home/scene-state";
import { useHydrated } from "@/hooks/use-hydrated";
import { useWebGLSupport } from "@/hooks/use-webgl-support";
import { gsap, ScrollTrigger, SplitText, useGSAP } from "@/lib/gsap";

const PageScene = dynamic(() => import("@/components/home/page-scene").then((m) => m.PageScene), {
  ssr: false,
  loading: () => null,
});

const SceneContext = createContext<RefObject<SceneState> | null>(null);

export function useSceneState(): RefObject<SceneState> {
  const context = useContext(SceneContext);
  if (!context) throw new Error("useSceneState must be used inside HomeExperience");
  return context;
}

export function HomeExperience({ children }: { children: ReactNode }) {
  const root = useRef<HTMLDivElement>(null);
  const state = useRef<SceneState>(createSceneState());
  const hydrated = useHydrated();
  const webgl = useWebGLSupport();
  const { resolvedTheme } = useTheme();

  useEffect(() => {
    const onMove = (event: PointerEvent) => {
      state.current.px = (event.clientX / window.innerWidth) * 2 - 1;
      state.current.py = (event.clientY / window.innerHeight) * 2 - 1;
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => window.removeEventListener("pointermove", onMove);
  }, []);

  useGSAP(
    () => {
      const q = gsap.utils.selector(root);

      // 1) The core travels from pose to pose as each section scrolls in.
      const scenes = q("[data-scene]") as HTMLElement[];
      scenes.forEach((section, index) => {
        if (index === 0) return;
        const from = POSES[scenes[index - 1].dataset.scene as SceneName];
        const to = POSES[section.dataset.scene as SceneName];
        if (!from || !to) return;
        gsap.fromTo(state.current.pose, { ...from }, {
          ...to,
          ease: "none",
          immediateRender: false,
          scrollTrigger: { trigger: section, start: "top bottom", end: "top top", scrub: 1 },
        });
      });

      // 2) Headings that decode letter by letter.
      (q("[data-scramble]") as HTMLElement[]).forEach((element) => {
        const text = element.textContent ?? "";
        element.setAttribute("aria-label", text);
        gsap.to(element, {
          duration: 1.4,
          scrambleText: { text, chars: "upperAndLowerCase", revealDelay: 0.3, speed: 0.5 },
          scrollTrigger: { trigger: element, start: "top 88%", toggleActions: "play none none none" },
        });
      });

      // 3) Big headings that rise line by line.
      const splits = (q("[data-split-lines]") as HTMLElement[]).map((element) =>
        SplitText.create(element, {
          type: "lines",
          mask: "lines",
          autoSplit: true,
          onSplit(self) {
            gsap.set(element, { autoAlpha: 1 });
            return gsap.from(self.lines, {
              yPercent: 110,
              duration: 1.1,
              stagger: 0.1,
              ease: "expo.out",
              scrollTrigger: { trigger: element, start: "top 85%", toggleActions: "play none none none" },
            });
          },
        }),
      );

      // 4) Blocks that open from a rounded mask.
      (q("[data-clip-reveal]") as HTMLElement[]).forEach((element) => {
        gsap.fromTo(
          element,
          { clipPath: "inset(10% 6% 10% 6% round 2rem)" },
          {
            clipPath: "inset(0% 0% 0% 0% round 0rem)",
            ease: "none",
            scrollTrigger: { trigger: element, start: "top bottom", end: "top 25%", scrub: true },
          },
        );
      });

      // 5) Parallax.
      (q("[data-parallax]") as HTMLElement[]).forEach((element) => {
        const speed = Number(element.dataset.parallax) || 0.2;
        gsap.to(element, {
          yPercent: -100 * speed,
          ease: "none",
          scrollTrigger: { trigger: element, start: "top bottom", end: "bottom top", scrub: true },
        });
      });

      ScrollTrigger.refresh();
      return () => splits.forEach((split) => split.revert());
    },
    { scope: root },
  );

  return (
    <SceneContext.Provider value={state}>
      {hydrated && webgl && (
        <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0">
          <PageScene state={state} dark={resolvedTheme === "dark"} />
        </div>
      )}
      <div ref={root} className="relative z-10">
        {children}
      </div>
    </SceneContext.Provider>
  );
}