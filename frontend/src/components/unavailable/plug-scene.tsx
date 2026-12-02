"use client";

import { animate, motion, useMotionValue, useReducedMotion, useTransform, type Transition } from "motion/react";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { returnPath } from "@/lib/unavailable";
import { cn } from "@/lib/utils";

import styles from "./plug-scene.module.css";

/**
 * The /unavailable scene: a plug that fell out of its socket. Dropping it in the socket, the
 * "Try again" button and timed checks (with backoff) all ask /unavailable/status; once the
 * backend is up the user goes back to ?from= (checked with safeNextPath), or /chat.
 *
 * The drawing is decorative (aria-hidden): the button is the accessible control, and a polite
 * live region announces only the result of a check the user started, or success.
 */

// Scene coordinates are pixels: the drawing is 320 × 200 and never scaled, so drag deltas match.
const WIDTH = 320;
const HEIGHT = 200;
const SOCKET = { x: 270, y: 80 }; // face of the socket, between its two holes
const INSERTED = { x: 282, y: 80 }; // prong tips inside the wall plate
const REST = { x: 150, y: 168 }; // lying on the floor
const SNAP_DISTANCE = 48;
const CABLE_START = { x: -10, y: 150 };
const CABLE_OFFSET = 50; // from the prong tips back to where the cable leaves the plug

const DELAYS_S = [3, 5, 8, 13, 20, 30];
const MIN_CHECK_MS = 700; // so the plug does not pop straight back out
const REDIRECT_MS = 900;

const FAILURES = [
  "Nope, still unplugged. Our backend is having a moment.",
  "Still nothing. We jiggled the cable and everything.",
  "The server asked for five more minutes.",
  "No spark yet. It's not you, it's us.",
];
const SUCCESS = "Plugged in! Taking you back…";

type Phase = "waiting" | "checking" | "up";
type Source = "drag" | "button" | "auto";

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

async function backendIsUp(): Promise<boolean> {
  try {
    const response = await fetch("/unavailable/status", { cache: "no-store", signal: AbortSignal.timeout(6_000) });
    if (!response.ok) return false;
    const body = (await response.json()) as { ok?: unknown };
    return body.ok === true;
  } catch {
    return false;
  }
}

export function PlugScene() {
  const reduce = useReducedMotion() ?? false;
  const x = useMotionValue(REST.x);
  const y = useMotionValue(REST.y);
  const cable = useTransform(() => {
    const ax = x.get() - CABLE_OFFSET;
    const ay = y.get();
    const sag = Math.min(ay + 45, HEIGHT - 4);
    return `M ${CABLE_START.x} ${CABLE_START.y} C 40 ${HEIGHT - 6}, ${ax - 55} ${sag}, ${ax} ${ay}`;
  });

  const [phase, setPhase] = useState<Phase>("waiting");
  const [seconds, setSeconds] = useState(DELAYS_S[0]);
  const [message, setMessage] = useState("");
  const [inserted, setInserted] = useState(false);
  const busy = useRef(false);
  const attempt = useRef(0);
  const failures = useRef(0);
  const secondsLeft = useRef(DELAYS_S[0]);

  const move = (to: { x: number; y: number }, transition: Transition, yTransition: Transition = transition) => {
    const instant: Transition = { duration: 0 };
    return Promise.all([
      animate(x, to.x, reduce ? instant : transition),
      animate(y, to.y, reduce ? instant : yTransition),
    ]);
  };

  const plugIn = async () => {
    setInserted(true);
    await move(INSERTED, { type: "spring", stiffness: 420, damping: 32 });
  };

  const popOut = async () => {
    setInserted(false);
    await move(
      REST,
      { type: "spring", stiffness: 160, damping: 13 },
      { type: "spring", stiffness: 220, damping: 12, velocity: -650 }, // a little hop on the way out
    );
  };

  const schedule = () => {
    const delay = DELAYS_S[Math.min(attempt.current, DELAYS_S.length - 1)];
    attempt.current += 1;
    secondsLeft.current = delay;
    setSeconds(delay);
    setPhase("waiting");
  };

  const check = async (source: Source) => {
    if (busy.current) return;
    busy.current = true;
    setPhase("checking");
    if (source === "button") await plugIn();

    const [up] = await Promise.all([backendIsUp(), wait(source === "auto" ? 0 : MIN_CHECK_MS)]);
    if (up) {
      if (source === "auto") await plugIn();
      setPhase("up");
      setMessage(SUCCESS);
      await wait(reduce ? 300 : REDIRECT_MS);
      const from = new URLSearchParams(window.location.search).get("from");
      window.location.replace(returnPath(from) ?? "/chat"); // a full load, so the app layout runs again
      return;
    }

    if (source !== "auto") {
      // Timed checks fail quietly; only one the user started gets a (new) line.
      setMessage(FAILURES[failures.current % FAILURES.length]);
      failures.current += 1;
      await popOut();
    }
    busy.current = false;
    schedule();
  };

  // Effect Events: always see the latest state, without restarting the timer or listeners.
  const onTick = useEffectEvent(() => {
    if (document.hidden) return; // paused while the tab is in the background
    secondsLeft.current -= 1;
    setSeconds(secondsLeft.current);
    if (secondsLeft.current <= 0) void check("auto");
  });
  const onWake = useEffectEvent(() => {
    if (phase === "waiting" && !document.hidden) void check("auto");
  });

  useEffect(() => {
    if (phase !== "waiting") return;
    const id = window.setInterval(() => onTick(), 1_000);
    return () => window.clearInterval(id);
  }, [phase]);

  useEffect(() => {
    const wake = () => onWake();
    document.addEventListener("visibilitychange", wake);
    window.addEventListener("online", wake);
    return () => {
      document.removeEventListener("visibilitychange", wake);
      window.removeEventListener("online", wake);
    };
  }, []);

  const onDragEnd = () => {
    const near = Math.hypot(x.get() - SOCKET.x, y.get() - SOCKET.y) < SNAP_DISTANCE;
    if (near && !busy.current) {
      void plugIn().then(() => check("drag"));
    } else {
      void move(REST, { type: "spring", stiffness: 180, damping: 18 });
    }
  };

  const canDrag = phase === "waiting";

  return (
    <div className="flex w-full flex-col items-center gap-5">
      <div className="relative shrink-0 select-none" style={{ width: WIDTH, height: HEIGHT }} aria-hidden="true">
        {/* Floor, wall and cable, under the plug. */}
        <svg width={WIDTH} height={HEIGHT} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="absolute inset-0 overflow-visible">
          <line x1="0" y1="183" x2={WIDTH} y2="183" className="stroke-border" strokeWidth="2" strokeLinecap="round" />
          <rect x="294" y="0" width="26" height="183" className="fill-muted" />
          <motion.path d={cable} fill="none" className="stroke-foreground/70" strokeWidth="5" strokeLinecap="round" />
        </svg>

        {/* The plug: an HTML element, so dragging works the same everywhere. Its origin is the prong tips. */}
        <motion.div
          className={cn("absolute top-0 left-0 touch-none", canDrag ? "cursor-grab active:cursor-grabbing" : "cursor-default")}
          style={{ x, y, marginLeft: -52, marginTop: -16 }}
          drag={canDrag}
          dragMomentum={false}
          dragElastic={0}
          dragConstraints={{ left: 50, right: INSERTED.x, top: 24, bottom: REST.y }}
          onDragEnd={onDragEnd}
          whileDrag={reduce ? undefined : { scale: 1.06 }}
        >
          <svg width="52" height="32" viewBox="-52 -16 52 32" className="overflow-visible">
            <rect x="-52" y="-6" width="12" height="12" rx="3" className="fill-foreground/70" />
            <rect x="-42" y="-14" width="30" height="28" rx="6" className="fill-brand" />
            <path d="M-34 -7v14M-28 -7v14M-22 -7v14" className="stroke-background/50" strokeWidth="2" strokeLinecap="round" />
            <rect x="-13" y="-8" width="13" height="4" rx="1.5" className="fill-muted-foreground" />
            <rect x="-13" y="4" width="13" height="4" rx="1.5" className="fill-muted-foreground" />
          </svg>
        </motion.div>

        {/* Wall plate and socket, over the plug so inserted prongs disappear into it. */}
        <svg
          width={WIDTH}
          height={HEIGHT}
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          className="pointer-events-none absolute inset-0 overflow-visible"
        >
          <rect x="270" y="42" width="26" height="76" rx="7" className="fill-card stroke-border" strokeWidth="2" />
          <rect x="270" y="72" width="7" height="4" rx="1" className="fill-foreground/60" />
          <rect x="270" y="84" width="7" height="4" rx="1" className="fill-foreground/60" />

          {phase === "up" ? (
            <circle cx={SOCKET.x} cy={SOCKET.y} r="22" className={cn(styles.glow, "fill-emerald-500/25")} />
          ) : phase === "checking" && inserted ? (
            <circle cx={SOCKET.x} cy={SOCKET.y} r="16" className={cn(styles.pulse, "fill-brand/30")} />
          ) : !inserted ? (
            <g className="stroke-brand" strokeWidth="2.5" strokeLinecap="round">
              <path className={styles.spark} d="M264 70 L254 62" />
              <path className={styles.spark} d="M264 80 L252 80" />
              <path className={styles.spark} d="M264 90 L254 98" />
            </g>
          ) : null}
        </svg>
      </div>

      <p className="text-xs text-muted-foreground" aria-hidden="true">
        {phase === "waiting" ? "Drag the plug into the socket" : " "}
      </p>

      <p
        role="status"
        aria-live="polite"
        className={cn("min-h-6 max-w-sm text-sm font-medium", phase === "up" && "text-emerald-600 dark:text-emerald-400")}
      >
        {message}
      </p>

      <div className="flex flex-col items-center gap-2">
        <Button size="lg" className="min-w-32 px-4" onClick={() => void check("button")} aria-busy={phase === "checking"}>
          {phase === "checking" ? "Checking…" : "Try again"}
        </Button>
        <p className="min-h-4 text-xs text-muted-foreground tabular-nums" aria-hidden="true">
          {phase === "waiting" ? `Checking again in ${seconds}s` : phase === "checking" ? "Checking…" : ""}
        </p>
      </div>
    </div>
  );
}
