export interface Pose {
  /** Horizontal position at desktop width. Scaled down on narrow screens. */
  x: number;
  y: number;
  scale: number;
  /** 0 = crystal, 1 = knot */
  knot: number;
  /** Size of the three orbiting source nodes, 0 to 1 */
  orbit: number;
  /** Strength of the pulse rings, 0 to 1 */
  ring: number;
  /** How much the hero's card absorption charges the core, 0 to 1 */
  glow: number;
  opacity: number;
}

export type SceneName = "hero" | "sources" | "story" | "features" | "cta" | "footer";

export const POSES: Record<SceneName, Pose> = {
  hero: { x: 1.9, y: 0, scale: 1, knot: 0, orbit: 0, ring: 0, glow: 1, opacity: 1 },
  sources: { x: -3.4, y: -0.2, scale: 0.85, knot: 0, orbit: 1, ring: 0.4, glow: 0, opacity: 1 },
  story: { x: -4.4, y: -2.3, scale: 0.4, knot: 0, orbit: 0, ring: 0, glow: 0, opacity: 0.9 },
  features: { x: 4.2, y: 2.2, scale: 0.5, knot: 1, orbit: 0, ring: 0, glow: 0, opacity: 0.8 },
  cta: { x: 3.1, y: 0, scale: 1.3, knot: 1, orbit: 0.6, ring: 1, glow: 0, opacity: 1 },
  footer: { x: 3.1, y: -3.5, scale: 0.7, knot: 1, orbit: 0, ring: 0, glow: 0, opacity: 0 },
};

export interface SceneState {
  /** Scroll progress through the hero, written by ScrollTrigger. */
  hero: number;
  /** The same value, smoothed in the render loop. */
  heroSmooth: number;
  /** Pointer position, -1 to 1. */
  px: number;
  py: number;
  /** Current pose, animated by ScrollTrigger between section poses. */
  pose: Pose;
}

export const createSceneState = (): SceneState => ({
  hero: 0,
  heroSmooth: 0,
  px: 0,
  py: 0,
  pose: { ...POSES.hero },
});