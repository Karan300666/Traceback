"use client";

import { FileText, ListChecks, Mail } from "lucide-react";
import {
    motion,
    type MotionValue,
} from "motion/react";
import { useState, type ReactNode } from "react";
import { useHydrated } from "@/hooks/use-hydrated";
import { useMediaQuery } from "@/hooks/use-media-query";

import { Logo } from "@/components/brand/logo";
import { ParallaxLayer } from "@/components/motion/parallax-layer";
import { APP_NAME } from "@/lib/config";

const W = 560;
const H = 360;
const CENTER = { x: 280, y: 180 };
const SAMPLE_STEPS = 48;

type NodeId = "gmail" | "jira" | "notion";

interface Point {
    x: number;
    y: number;
}

interface NodeData {
    id: NodeId;
    label: string;
    at: Point;
    icon: ReactNode;
    color: string;
    float: number;
}

const NODES: NodeData[] = [
    {
        id: "gmail",
        label: "Gmail",
        at: { x: 85, y: 85 },
        icon: <Mail className="size-6" />,
        color: "#EA4335",
        float: 6,
    },
    {
        id: "jira",
        label: "Jira",
        at: { x: 475, y: 85 },
        icon: <ListChecks className="size-6" />,
        color: "#579DFF",
        float: 7,
    },
    {
        id: "notion",
        label: "Notion",
        at: { x: 280, y: 320 },
        icon: <FileText className="size-6" />,
        color: "#A1A1AA",
        float: 5.5,
    },
];

const DUST: Point[] = Array.from({ length: 22 }, (_, i) => ({
    x: 25 + ((i * 83) % 510),
    y: 20 + ((i * 67) % 320),
}));

function getControlPoint(from: Point, to: Point, bend: number): Point {
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const length = Math.hypot(dx, dy) || 1;

    return {
        x: (from.x + to.x) / 2 - (dy / length) * bend,
        y: (from.y + to.y) / 2 + (dx / length) * bend,
    };
}

function getPath(from: Point, to: Point, bend: number) {
    const control = getControlPoint(from, to, bend);

    const samples = Array.from(
        { length: SAMPLE_STEPS + 1 },
        (_, i) => {
            const t = i / SAMPLE_STEPS;
            const u = 1 - t;

            return {
                x:
                    u * u * from.x +
                    2 * u * t * control.x +
                    t * t * to.x,
                y:
                    u * u * from.y +
                    2 * u * t * control.y +
                    t * t * to.y,
            };
        }
    );

    return {
        d: `M ${from.x} ${from.y} Q ${control.x} ${control.y} ${to.x} ${to.y}`,
        samples,
    };
}

const LINKS = NODES.map((node, index) => ({
    id: node.id,
    ...getPath(
        node.at,
        CENTER,
        [-48, 48, -35][index]
    ),
}));

const pct = (value: number, total: number) =>
    `${(value / total) * 100}%`;

function Orbit({
    size,
    duration,
    reverse = false,
    reduced,
}: {
    size: number;
    duration: number;
    reverse?: boolean;
    reduced: boolean | null;
}) {
    return (
        <motion.div
            className="absolute aspect-square rounded-full border border-dashed border-brand/20"
            style={{
                width: `${(size / W) * 100}%`,
                left: pct(CENTER.x, W),
                top: pct(CENTER.y, H),
                translate: "-50% -50%",
            }}
            animate={reduced ? undefined : {
                rotate: reverse ? -360 : 360,
            }}
            transition={{
                duration,
                repeat: Infinity,
                ease: "linear",
            }}
        >
            {!reduced && (
                <motion.div
                    className="absolute left-1/2 top-0 size-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-brand shadow-[0_0_12px_3px_var(--brand-glow)]"
                    animate={{ opacity: [0.4, 1, 0.4] }}
                    transition={{
                        duration: 2,
                        repeat: Infinity,
                    }}
                />
            )}
        </motion.div>
    );
}

interface BrandIllustrationProps {
    x: MotionValue<number>;
    y: MotionValue<number>;
}

export function BrandIllustration({
    x,
    y,
}: BrandIllustrationProps) {
    const [hovered, setHovered] = useState<NodeId | null>(null);
    const reducedMotionPreference = useMediaQuery("(prefers-reduced-motion: reduce)");
    const hydrated = useHydrated();
    const reduced = hydrated ? reducedMotionPreference : false;

    return (
        <div
            aria-hidden="true"
            className="relative aspect-[14/9] w-full"
            style={{
                containerType: "size",
                maxWidth: "560px",
            }}
        >
            {/* Ambient background */}

            <ParallaxLayer
                x={x}
                y={y}
                depth={5}
                className="absolute inset-0"
            >
                <div
                    className="absolute left-1/2 top-1/2 size-[65%] -translate-x-1/2 -translate-y-1/2 rounded-full opacity-30 blur-[90px]"
                    style={{
                        background:
                            "radial-gradient(circle, var(--brand-glow), transparent 70%)",
                    }}
                />

                {DUST.map((point, i) => (
                    <motion.span
                        key={i}
                        className="absolute size-1 rounded-full bg-brand/40"
                        style={{
                            left: pct(point.x, W),
                            top: pct(point.y, H),
                        }}
                        animate={reduced ? undefined : {
                            opacity: [0.1, 0.8, 0.1],
                            scale: [0.7, 1.5, 0.7],
                            y: [0, -10, 0],
                        }}
                        transition={{
                            duration: 3 + (i % 5),
                            repeat: Infinity,
                            delay: i * 0.2,
                            ease: "easeInOut",
                        }}
                    />
                ))}
            </ParallaxLayer>

            {/* Orbital rings */}

            <ParallaxLayer
                x={x}
                y={y}
                depth={8}
                className="absolute inset-0"
            >
                <Orbit
                    size={145}
                    duration={45}
                    reduced={reduced}
                />

                <Orbit
                    size={230}
                    duration={70}
                    reverse
                    reduced={reduced}
                />

                <Orbit
                    size={330}
                    duration={100}
                    reduced={reduced}
                />
            </ParallaxLayer>

            {/* Animated connections */}

            <ParallaxLayer
                x={x}
                y={y}
                depth={14}
                className="absolute inset-0"
            >
                <svg
                    viewBox={`0 0 ${W} ${H}`}
                    className="absolute inset-0 size-full overflow-visible"
                    fill="none"
                >
                    {LINKS.map((link, i) => (
                        <g key={link.id}>
                            {/* Base connection */}

                            <path
                                d={link.d}
                                className="stroke-foreground/15"
                                strokeWidth="1.5"
                                strokeDasharray="4 7"
                            />

                            {/* Active connection */}

                            <motion.path
                                d={link.d}
                                className="stroke-brand"
                                strokeWidth="2"
                                strokeLinecap="round"
                                animate={{
                                    opacity:
                                        hovered === link.id
                                            ? 1
                                            : 0.25,
                                }}
                                transition={{ duration: 0.3 }}
                            />

                            {/* Flowing data particles */}

                            {!reduced && (
                                <>
                                    <motion.circle
                                        r="3"
                                        className="fill-brand"
                                        initial={{
                                            opacity: 0,
                                            x: link.samples[0].x,
                                            y: link.samples[0].y,
                                        }}
                                        animate={{
                                            x: link.samples.map(p => p.x),
                                            y: link.samples.map(p => p.y),
                                            opacity: [
                                                0, 1, 1, 0,
                                            ],
                                        }}
                                        transition={{
                                            duration: 3.5 + i,
                                            delay: 1 + i * 1.2,
                                            repeat: Infinity,
                                            repeatDelay: 0.5,
                                            ease: "linear",
                                        }}
                                    />

                                    <motion.circle
                                        r="1.5"
                                        className="fill-brand/60"
                                        initial={{
                                            opacity: 0,
                                            x: link.samples[0].x,
                                            y: link.samples[0].y,
                                        }}
                                        animate={{
                                            x: link.samples.map(p => p.x),
                                            y: link.samples.map(p => p.y),
                                            opacity: [
                                                0, 0.8, 0.8, 0,
                                            ],
                                        }}
                                        transition={{
                                            duration: 3.5 + i,
                                            delay: 1.5 + i * 1.2,
                                            repeat: Infinity,
                                            repeatDelay: 0.5,
                                            ease: "linear",
                                        }}
                                    />
                                </>
                            )}
                        </g>
                    ))}
                </svg>
            </ParallaxLayer>

            {/* Central Traceback hub */}

            <ParallaxLayer
                x={x}
                y={y}
                depth={22}
                className="absolute inset-0"
            >
                <div
                    className="absolute -translate-x-1/2 -translate-y-1/2"
                    style={{
                        left: pct(CENTER.x, W),
                        top: pct(CENTER.y, H),
                    }}
                >
                    <motion.div
                        initial={{
                            opacity: 0,
                            scale: 0.7,
                        }}
                        animate={{
                            opacity: 1,
                            scale: 1,
                        }}
                        transition={{
                            type: "spring",
                            stiffness: 130,
                            damping: 16,
                            delay: 0.2,
                        }}
                        className="relative flex flex-col items-center gap-3"
                    >
                        {/* Glow */}

                        <motion.div
                            className="absolute inset-0 rounded-[35px] bg-brand/20 blur-2xl"
                            animate={reduced ? undefined : {
                                opacity: [0.25, 0.65, 0.25],
                                scale: [0.9, 1.15, 0.9],
                            }}
                            transition={{
                                duration: 4,
                                repeat: Infinity,
                            }}
                        />

                        {/* Logo card */}

                        <motion.div
                            whileHover={
                                reduced ? undefined : {
                                    scale: 1.06,
                                    rotate: -3,
                                }
                            }
                            className="relative grid size-24 place-items-center rounded-[28px] border border-brand/30 bg-card/90 shadow-[0_0_35px_var(--brand-glow)] backdrop-blur-xl"
                        >
                            <Logo
                                withWordmark={false}
                                className="[&_svg]:size-11"
                            />

                            <motion.span
                                className="absolute -right-1 -top-1 size-3 rounded-full border-2 border-background bg-emerald-400"
                                animate={reduced ? undefined : {
                                    scale: [1, 1.3, 1],
                                }}
                                transition={{
                                    duration: 2,
                                    repeat: Infinity,
                                }}
                            />
                        </motion.div>

                        <div className="relative text-center">
                            <p className="font-heading text-sm font-semibold tracking-wide">
                                {APP_NAME}
                            </p>
                            <p className="mt-1 text-[10px] text-muted-foreground">
                                Connected workspace
                            </p>
                        </div>
                    </motion.div>
                </div>

                {/* Application cards */}

                {NODES.map((node, i) => (
                    <div
                        key={node.id}
                        className="absolute -translate-x-1/2 -translate-y-1/2"
                        style={{
                            left: pct(node.at.x, W),
                            top: pct(node.at.y, H),
                        }}
                    >
                        <motion.div
                            initial={{
                                opacity: 0,
                                scale: 0.5,
                                y: 15,
                            }}
                            animate={{
                                opacity: 1,
                                scale: 1,
                                y: 0,
                            }}
                            transition={{
                                type: "spring",
                                stiffness: 150,
                                damping: 17,
                                delay: 0.7 + i * 0.2,
                            }}
                        >
                            <motion.div
                                className="group flex cursor-default flex-col items-center gap-2"
                                animate={reduced ? undefined : {
                                    y: [0, -7, 0],
                                }}
                                transition={{
                                    duration: node.float,
                                    repeat: Infinity,
                                    ease: "easeInOut",
                                    delay: i * 0.6,
                                }}
                                whileHover={
                                    reduced ? undefined : {
                                        scale: 1.1,
                                        y: -5,
                                    }
                                }
                                onHoverStart={() =>
                                    setHovered(node.id)
                                }
                                onHoverEnd={() =>
                                    setHovered(null)
                                }
                            >
                                {/* App card */}

                                <motion.div
                                    className="relative grid size-[66px] place-items-center rounded-[20px] border border-border/80 bg-card/90 text-foreground shadow-lg backdrop-blur-xl transition-colors duration-300 group-hover:border-brand/60"
                                    animate={{
                                        boxShadow:
                                            hovered === node.id
                                                ? "0 0 30px var(--brand-glow)"
                                                : "0 8px 25px rgba(0,0,0,0.08)",
                                    }}
                                >
                                    <span
                                        style={{ color: node.color }}
                                    >
                                        {node.icon}
                                    </span>

                                    <motion.span
                                        className="absolute -right-1 -top-1 size-2.5 rounded-full bg-emerald-400 ring-4 ring-card"
                                        animate={reduced ? undefined : {
                                            opacity: [0.6, 1, 0.6],
                                        }}
                                        transition={{
                                            duration: 2,
                                            repeat: Infinity,
                                        }}
                                    />
                                </motion.div>

                                {/* App name */}

                                <span className="text-xs font-medium text-muted-foreground transition-colors group-hover:text-foreground">
                                    {node.label}
                                </span>
                            </motion.div>
                        </motion.div>
                    </div>
                ))}
            </ParallaxLayer>
        </div>
    );
}
