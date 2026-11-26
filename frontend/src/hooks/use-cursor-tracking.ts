import { useMotionValue, useReducedMotion, useSpring } from "motion/react";
import { useEffect, type RefObject } from "react";

const SMOOTHING = { stiffness: 80, damping: 20, mass: 0.8 };

/**
 * Tracks the mouse inside an element.
 * px, py: pixel position (raw). x, y: -0.5..0.5 position, smoothed with a spring.
 */
export function useCursorTracking(ref: RefObject<HTMLElement | null>) {
    const reduced = useReducedMotion();
    const px = useMotionValue(-1000);
    const py = useMotionValue(-1000);
    const nx = useMotionValue(0);
    const ny = useMotionValue(0);
    const x = useSpring(nx, SMOOTHING);
    const y = useSpring(ny, SMOOTHING);

    useEffect(() => {
        const element = ref.current;
        if (!element || reduced) return;

        const onMove = (event: PointerEvent) => {
            if (event.pointerType !== "mouse") return;
            const rect = element.getBoundingClientRect();
            const localX = event.clientX - rect.left;
            const localY = event.clientY - rect.top;
            px.set(localX);
            py.set(localY);
            nx.set(localX / rect.width - 0.5);
            ny.set(localY / rect.height - 0.5);
        };
        const onLeave = () => {
            px.set(-1000);
            py.set(-1000);
            nx.set(0);
            ny.set(0);
        };

        element.addEventListener("pointermove", onMove);
        element.addEventListener("pointerleave", onLeave);
        return () => {
            element.removeEventListener("pointermove", onMove);
            element.removeEventListener("pointerleave", onLeave);
        };
    }, [ref, reduced, px, py, nx, ny]);

    return { px, py, x, y };
}